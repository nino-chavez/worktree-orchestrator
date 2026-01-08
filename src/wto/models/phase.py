"""Phase and Checkpoint models."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class PhaseStatus(str, Enum):
    """Status of a phase."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETE = "complete"
    BLOCKED = "blocked"
    FAILED = "failed"


@dataclass
class Checkpoint:
    """A checkpoint within a phase."""
    id: str
    description: str
    files: list[str] = field(default_factory=list)

    # Runtime state
    completed_at: Optional[str] = None
    commit_sha: Optional[str] = None
    notes: Optional[str] = None

    @property
    def is_complete(self) -> bool:
        return self.completed_at is not None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "description": self.description,
            "files": self.files,
            "completed_at": self.completed_at,
            "commit_sha": self.commit_sha,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Checkpoint":
        return cls(
            id=data["id"],
            description=data["description"],
            files=data.get("files", []),
            completed_at=data.get("completed_at"),
            commit_sha=data.get("commit_sha"),
            notes=data.get("notes"),
        )


@dataclass
class Phase:
    """A development phase that can run in a worktree."""
    id: str
    name: str
    description: str = ""

    # Worktree configuration
    worktree: Optional[str] = None  # None = main worktree
    branch: str = ""

    # Execution grouping
    group: str = "parallel-1"  # e.g., "parallel-1", "serial-1"
    depends_on: list[str] = field(default_factory=list)

    # File ownership (glob patterns)
    owns: list[str] = field(default_factory=list)

    # Checkpoints
    checkpoints: list[Checkpoint] = field(default_factory=list)

    # Context files for agent
    context: list[str] = field(default_factory=list)

    # Runtime state
    status: PhaseStatus = PhaseStatus.PENDING
    worktree_path: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    current_checkpoint_index: int = 0
    error: Optional[str] = None

    @property
    def is_parallel(self) -> bool:
        return self.group.startswith("parallel")

    @property
    def is_serial(self) -> bool:
        return self.group.startswith("serial")

    @property
    def group_number(self) -> int:
        """Extract the numeric part of the group (e.g., 'parallel-2' -> 2)."""
        try:
            return int(self.group.split("-")[1])
        except (IndexError, ValueError):
            return 1

    def can_start(self, completed_phases: set[str]) -> bool:
        """Check if all dependencies are satisfied."""
        return all(dep in completed_phases for dep in self.depends_on)

    def next_checkpoint(self) -> Optional[Checkpoint]:
        """Get the next incomplete checkpoint."""
        for cp in self.checkpoints:
            if not cp.is_complete:
                return cp
        return None

    def completion_progress(self) -> tuple[int, int]:
        """Return (completed, total) checkpoint counts."""
        completed = sum(1 for cp in self.checkpoints if cp.is_complete)
        return completed, len(self.checkpoints)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "worktree": self.worktree,
            "branch": self.branch,
            "group": self.group,
            "depends_on": self.depends_on,
            "owns": self.owns,
            "checkpoints": [cp.to_dict() for cp in self.checkpoints],
            "context": self.context,
            "status": self.status.value,
            "worktree_path": self.worktree_path,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "current_checkpoint_index": self.current_checkpoint_index,
            "error": self.error,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Phase":
        checkpoints = [Checkpoint.from_dict(cp) for cp in data.get("checkpoints", [])]
        status = PhaseStatus(data.get("status", "pending"))

        return cls(
            id=data["id"],
            name=data["name"],
            description=data.get("description", ""),
            worktree=data.get("worktree"),
            branch=data.get("branch", ""),
            group=data.get("group", "parallel-1"),
            depends_on=data.get("depends_on", []),
            owns=data.get("owns", []),
            checkpoints=checkpoints,
            context=data.get("context", []),
            status=status,
            worktree_path=data.get("worktree_path"),
            started_at=data.get("started_at"),
            completed_at=data.get("completed_at"),
            current_checkpoint_index=data.get("current_checkpoint_index", 0),
            error=data.get("error"),
        )
