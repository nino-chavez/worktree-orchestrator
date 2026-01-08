"""Orchestrator state model."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Literal

from .phase import Phase, PhaseStatus


ExecutionStage = Literal[
    "init",       # Not yet started
    "parallel",   # Parallel phases running
    "merge",      # Merging parallel branches
    "serial",     # Serial phases running
    "cleanup",    # Cleaning up worktrees
    "complete",   # All done
]


@dataclass
class PhaseState:
    """Runtime state for a single phase."""
    phase_id: str
    status: PhaseStatus
    worktree_path: Optional[str] = None
    branch_name: str = ""
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    checkpoints: list[dict] = field(default_factory=list)
    current_checkpoint_index: int = 0
    error_message: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "phase_id": self.phase_id,
            "status": self.status.value if isinstance(self.status, PhaseStatus) else self.status,
            "worktree_path": self.worktree_path,
            "branch_name": self.branch_name,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "checkpoints": self.checkpoints,
            "current_checkpoint_index": self.current_checkpoint_index,
            "error_message": self.error_message,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PhaseState":
        status = data.get("status", "pending")
        if isinstance(status, str):
            status = PhaseStatus(status)
        return cls(
            phase_id=data["phase_id"],
            status=status,
            worktree_path=data.get("worktree_path"),
            branch_name=data.get("branch_name", ""),
            started_at=data.get("started_at"),
            completed_at=data.get("completed_at"),
            checkpoints=data.get("checkpoints", []),
            current_checkpoint_index=data.get("current_checkpoint_index", 0),
            error_message=data.get("error_message"),
        )


@dataclass
class OrchestratorState:
    """Complete orchestrator state."""
    # Metadata
    version: str = "1.0"
    mode: str = "predefined"  # "predefined" or "dynamic"
    task_description: Optional[str] = None  # For dynamic mode

    # Execution tracking
    execution_stage: ExecutionStage = "init"
    project_path: str = ""

    # Phase states
    phases: dict[str, PhaseState] = field(default_factory=dict)
    dependencies: dict[str, list[str]] = field(default_factory=dict)

    # File ownership rules (serialized)
    file_ownership_rules: list[dict] = field(default_factory=list)

    # Integration tracking
    integration_branch: str = "feature/integration"
    merge_order: list[str] = field(default_factory=list)
    merged_phases: list[str] = field(default_factory=list)

    # Approval gates
    approval_gates_completed: list[str] = field(default_factory=list)

    # Ephemeral docs tracking
    ephemeral_docs: list[str] = field(default_factory=list)

    # Timestamps
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())

    # Completion
    is_complete: bool = False
    has_error: bool = False

    def touch(self):
        """Update the updated_at timestamp."""
        self.updated_at = datetime.now().isoformat()

    def get_phase(self, phase_id: str) -> Optional[PhaseState]:
        """Get a phase by ID."""
        return self.phases.get(phase_id)

    def set_phase_status(self, phase_id: str, status: PhaseStatus):
        """Update a phase's status."""
        if phase_id in self.phases:
            self.phases[phase_id].status = status
            if status == PhaseStatus.IN_PROGRESS and not self.phases[phase_id].started_at:
                self.phases[phase_id].started_at = datetime.now().isoformat()
            elif status == PhaseStatus.COMPLETE:
                self.phases[phase_id].completed_at = datetime.now().isoformat()
            self.touch()

    def get_completed_phases(self) -> set[str]:
        """Get IDs of all completed phases."""
        return {
            phase_id
            for phase_id, phase in self.phases.items()
            if phase.status == PhaseStatus.COMPLETE
        }

    def get_parallel_phases(self, group_num: int = 1) -> list[str]:
        """Get phase IDs for a parallel group."""
        # This requires config info - return merge_order for parallel-1
        if group_num == 1:
            return self.merge_order
        return []

    def all_parallel_complete(self) -> bool:
        """Check if all parallel phases are complete."""
        for phase_id in self.merge_order:
            phase = self.phases.get(phase_id)
            if phase and phase.status != PhaseStatus.COMPLETE:
                return False
        return True

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "mode": self.mode,
            "task_description": self.task_description,
            "execution_stage": self.execution_stage,
            "project_path": self.project_path,
            "phases": {k: v.to_dict() for k, v in self.phases.items()},
            "dependencies": self.dependencies,
            "file_ownership_rules": self.file_ownership_rules,
            "integration_branch": self.integration_branch,
            "merge_order": self.merge_order,
            "merged_phases": self.merged_phases,
            "approval_gates_completed": self.approval_gates_completed,
            "ephemeral_docs": self.ephemeral_docs,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "is_complete": self.is_complete,
            "has_error": self.has_error,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "OrchestratorState":
        phases = {
            k: PhaseState.from_dict(v)
            for k, v in data.get("phases", {}).items()
        }
        return cls(
            version=data.get("version", "1.0"),
            mode=data.get("mode", "predefined"),
            task_description=data.get("task_description"),
            execution_stage=data.get("execution_stage", "init"),
            project_path=data.get("project_path", ""),
            phases=phases,
            dependencies=data.get("dependencies", {}),
            file_ownership_rules=data.get("file_ownership_rules", []),
            integration_branch=data.get("integration_branch", "feature/integration"),
            merge_order=data.get("merge_order", []),
            merged_phases=data.get("merged_phases", []),
            approval_gates_completed=data.get("approval_gates_completed", []),
            ephemeral_docs=data.get("ephemeral_docs", []),
            created_at=data.get("created_at", datetime.now().isoformat()),
            updated_at=data.get("updated_at", datetime.now().isoformat()),
            is_complete=data.get("is_complete", False),
            has_error=data.get("has_error", False),
        )
