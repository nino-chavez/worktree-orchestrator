"""State management for the orchestrator."""

import json
from pathlib import Path
from datetime import datetime
from typing import Optional

from ..models.state import OrchestratorState, PhaseState
from ..models.phase import PhaseStatus, Checkpoint
from ..models.ownership import FileOwnership
from .config import Config, PhaseConfig


class StateManager:
    """Manages orchestrator state persistence."""

    def __init__(self, config: Config):
        self.config = config
        self.state_file = config.state_file
        self._state: Optional[OrchestratorState] = None

    @property
    def state(self) -> OrchestratorState:
        """Get current state, loading if needed."""
        if self._state is None:
            self._state = self.load()
        return self._state

    def load(self) -> OrchestratorState:
        """Load state from file or create initial state."""
        if self.state_file.exists():
            with open(self.state_file) as f:
                data = json.load(f)
                return OrchestratorState.from_dict(data)
        return self._create_initial_state()

    def save(self):
        """Save current state to file."""
        if self._state is None:
            return
        self._state.touch()
        with open(self.state_file, "w") as f:
            json.dump(self._state.to_dict(), f, indent=2)

    def _create_initial_state(self) -> OrchestratorState:
        """Create initial state from configuration."""
        state = OrchestratorState(
            version="1.0",
            mode=self.config.mode,
            execution_stage="init",
            project_path=str(self.config.project_path),
            integration_branch=self.config.git.integration_branch,
        )

        # Build phases from config
        for phase_config in self.config.phases:
            phase_state = self._phase_state_from_config(phase_config)
            state.phases[phase_config.id] = phase_state

        # Build dependencies
        for phase_config in self.config.phases:
            state.dependencies[phase_config.id] = phase_config.depends_on

        # Build file ownership rules
        ownership = FileOwnership.from_config(
            phases=[p.model_dump() for p in self.config.phases],
            conflict_zones=self.config.conflict_zones,
        )
        state.file_ownership_rules = ownership.to_rules_list()

        # Set merge order (parallel phases)
        state.merge_order = self.config.get_merge_order()

        return state

    def _phase_state_from_config(self, phase_config: PhaseConfig) -> PhaseState:
        """Create PhaseState from PhaseConfig."""
        worktree_path = self.config.get_worktree_path(phase_config.id)

        checkpoints = []
        for cp_config in phase_config.checkpoints:
            checkpoints.append({
                "id": cp_config.id,
                "description": cp_config.description,
                "files": cp_config.files,
                "completed_at": None,
                "commit_sha": None,
                "notes": None,
            })

        return PhaseState(
            phase_id=phase_config.id,
            status=PhaseStatus.PENDING,
            worktree_path=str(worktree_path) if worktree_path else None,
            branch_name=phase_config.branch,
            checkpoints=checkpoints,
        )

    def initialize(self) -> OrchestratorState:
        """Initialize state (create fresh state and save)."""
        self._state = self._create_initial_state()
        self.save()
        return self._state

    def reset(self):
        """Reset state to initial (deletes state file)."""
        if self.state_file.exists():
            self.state_file.unlink()
        self._state = None

    # ========================================
    # State Mutation Methods
    # ========================================

    def set_execution_stage(self, stage: str):
        """Set the execution stage."""
        self.state.execution_stage = stage
        self.save()

    def set_phase_status(self, phase_id: str, status: PhaseStatus):
        """Set a phase's status."""
        phase = self.state.phases.get(phase_id)
        if phase:
            phase.status = status
            if status == PhaseStatus.IN_PROGRESS and not phase.started_at:
                phase.started_at = datetime.now().isoformat()
            elif status == PhaseStatus.COMPLETE:
                phase.completed_at = datetime.now().isoformat()
            self.save()

    def complete_checkpoint(
        self,
        checkpoint_id: str,
        commit_sha: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> tuple[bool, str]:
        """
        Mark a checkpoint as complete.

        Returns:
            (success, message) tuple
        """
        # Find the checkpoint
        for phase_id, phase in self.state.phases.items():
            for cp in phase.checkpoints:
                if cp["id"] == checkpoint_id:
                    if cp.get("completed_at"):
                        return False, f"Checkpoint {checkpoint_id} is already complete"

                    cp["completed_at"] = datetime.now().isoformat()
                    cp["commit_sha"] = commit_sha
                    cp["notes"] = notes

                    # Update phase status
                    all_done = all(c.get("completed_at") for c in phase.checkpoints)
                    if all_done:
                        phase.status = PhaseStatus.COMPLETE
                        phase.completed_at = datetime.now().isoformat()
                    else:
                        phase.status = PhaseStatus.IN_PROGRESS
                        if not phase.started_at:
                            phase.started_at = datetime.now().isoformat()

                    self.save()
                    return True, f"Marked {checkpoint_id} as complete"

        return False, f"Checkpoint not found: {checkpoint_id}"

    def mark_merged(self, phase_id: str):
        """Mark a phase as merged."""
        if phase_id not in self.state.merged_phases:
            self.state.merged_phases.append(phase_id)
            self.save()

    def complete_approval_gate(self, gate: str):
        """Mark an approval gate as completed."""
        if gate not in self.state.approval_gates_completed:
            self.state.approval_gates_completed.append(gate)
            self.save()

    def add_ephemeral_doc(self, path: str):
        """Track an ephemeral document for cleanup."""
        if path not in self.state.ephemeral_docs:
            self.state.ephemeral_docs.append(path)
            self.save()

    def remove_ephemeral_doc(self, path: str):
        """Remove an ephemeral document from tracking."""
        if path in self.state.ephemeral_docs:
            self.state.ephemeral_docs.remove(path)
            self.save()

    # ========================================
    # Query Methods
    # ========================================

    def get_next_checkpoint(self, phase_id: str) -> Optional[dict]:
        """Get the next incomplete checkpoint for a phase."""
        phase = self.state.phases.get(phase_id)
        if not phase:
            return None

        for cp in phase.checkpoints:
            if not cp.get("completed_at"):
                return cp
        return None

    def get_all_checkpoints(self) -> list[tuple[str, dict]]:
        """Get all checkpoints across all phases."""
        checkpoints = []
        for phase_id, phase in self.state.phases.items():
            for cp in phase.checkpoints:
                checkpoints.append((phase_id, cp))
        return checkpoints

    def get_progress(self, phase_id: str) -> tuple[int, int]:
        """Get (completed, total) checkpoint count for a phase."""
        phase = self.state.phases.get(phase_id)
        if not phase:
            return 0, 0

        completed = sum(1 for cp in phase.checkpoints if cp.get("completed_at"))
        return completed, len(phase.checkpoints)

    def is_phase_complete(self, phase_id: str) -> bool:
        """Check if a phase is complete."""
        phase = self.state.phases.get(phase_id)
        return phase is not None and phase.status == PhaseStatus.COMPLETE

    def all_parallel_complete(self) -> bool:
        """Check if all parallel phases are complete."""
        for phase_id in self.state.merge_order:
            if not self.is_phase_complete(phase_id):
                return False
        return True

    def needs_approval(self, gate: str) -> bool:
        """Check if an approval gate is needed."""
        return gate not in self.state.approval_gates_completed
