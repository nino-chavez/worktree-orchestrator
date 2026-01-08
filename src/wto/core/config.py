"""Configuration loading and validation."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Any
import json
import yaml

from pydantic import BaseModel, Field


class CheckpointConfig(BaseModel):
    """Checkpoint configuration."""
    id: str
    description: str
    files: list[str] = Field(default_factory=list)


class PhaseConfig(BaseModel):
    """Phase configuration."""
    id: str
    name: str
    description: str = ""
    worktree: Optional[str] = None
    branch: str = ""
    group: str = "parallel-1"
    depends_on: list[str] = Field(default_factory=list)
    owns: list[str] = Field(default_factory=list)
    checkpoints: list[CheckpointConfig] = Field(default_factory=list)
    context: list[str] = Field(default_factory=list)


class GitConfig(BaseModel):
    """Git configuration."""
    worktree_dir: str = ".worktrees"
    branch_prefix: str = "feature/"
    integration_branch: str = "feature/integration"


class CommandsConfig(BaseModel):
    """Project commands configuration."""
    install: str = "npm install"
    check: str = "npm run check"
    test: str = "npm test"
    build: str = "npm run build"
    types: Optional[str] = None


class ApprovalGate(BaseModel):
    """Approval gate configuration."""
    before: str
    message: str = "Proceed?"


class DynamicConfig(BaseModel):
    """Dynamic mode configuration."""
    max_parallel_phases: int = 4
    max_serial_phases: int = 2
    always_conflict: list[str] = Field(default_factory=list)
    analysis_prompt: Optional[str] = None


class PostMergeHook(BaseModel):
    """Post-merge hook configuration."""
    command: str
    description: str = ""


class CleanupConfig(BaseModel):
    """Cleanup configuration."""
    ephemeral_docs: list[str] = Field(default_factory=list)
    message: str = "Remember to remove task-specific documentation before PR"


class OrchestratorConfig(BaseModel):
    """Complete orchestrator configuration."""
    version: str = "1.0"
    name: str = "orchestrator"
    mode: str = "predefined"

    commands: CommandsConfig = Field(default_factory=CommandsConfig)
    git: GitConfig = Field(default_factory=GitConfig)
    approval_gates: list[ApprovalGate] = Field(default_factory=list)
    post_merge: list[PostMergeHook] = Field(default_factory=list)
    cleanup: CleanupConfig = Field(default_factory=CleanupConfig)

    phases: list[PhaseConfig] = Field(default_factory=list)
    conflict_zones: list[str] = Field(default_factory=list)
    dynamic: DynamicConfig = Field(default_factory=DynamicConfig)


@dataclass
class Config:
    """Runtime configuration wrapper."""
    raw: OrchestratorConfig
    project_path: Path
    config_path: Path

    @property
    def version(self) -> str:
        return self.raw.version

    @property
    def name(self) -> str:
        return self.raw.name

    @property
    def mode(self) -> str:
        return self.raw.mode

    @property
    def phases(self) -> list[PhaseConfig]:
        return self.raw.phases

    @property
    def conflict_zones(self) -> list[str]:
        return self.raw.conflict_zones

    @property
    def git(self) -> GitConfig:
        return self.raw.git

    @property
    def commands(self) -> CommandsConfig:
        return self.raw.commands

    @property
    def approval_gates(self) -> list[ApprovalGate]:
        return self.raw.approval_gates

    @property
    def post_merge(self) -> list[PostMergeHook]:
        return self.raw.post_merge

    @property
    def cleanup(self) -> CleanupConfig:
        return self.raw.cleanup

    @property
    def dynamic(self) -> DynamicConfig:
        return self.raw.dynamic

    @property
    def worktree_dir(self) -> Path:
        return self.project_path / self.git.worktree_dir

    @property
    def state_file(self) -> Path:
        return self.project_path / ".wto-state.json"

    def get_phase(self, phase_id: str) -> Optional[PhaseConfig]:
        """Get a phase by ID."""
        for phase in self.phases:
            if phase.id == phase_id:
                return phase
        return None

    def get_worktree_path(self, phase_id: str) -> Optional[Path]:
        """Get the worktree path for a phase."""
        phase = self.get_phase(phase_id)
        if not phase:
            return None
        if phase.worktree:
            return self.worktree_dir / phase.worktree
        return self.project_path

    def get_parallel_phases(self) -> list[PhaseConfig]:
        """Get phases that can run in parallel (no dependencies)."""
        return [p for p in self.phases if not p.depends_on]

    def get_serial_phases(self) -> list[PhaseConfig]:
        """Get phases that have dependencies."""
        return [p for p in self.phases if p.depends_on]

    def get_merge_order(self) -> list[str]:
        """Get the order in which parallel phases should be merged."""
        return [p.id for p in self.get_parallel_phases()]


def load_config(
    project_path: Optional[Path] = None,
    config_path: Optional[Path] = None,
) -> Config:
    """
    Load orchestrator configuration.

    Args:
        project_path: Path to project root (default: current directory)
        config_path: Path to config file (default: project_path/orchestrator.yml)

    Returns:
        Config object

    Raises:
        FileNotFoundError: If config file not found
        ValueError: If config is invalid
    """
    if project_path is None:
        project_path = Path.cwd()
    else:
        project_path = Path(project_path)

    if config_path is None:
        # Try orchestrator.yml, then orchestrator.yaml
        for name in ["orchestrator.yml", "orchestrator.yaml"]:
            candidate = project_path / name
            if candidate.exists():
                config_path = candidate
                break
        if config_path is None:
            raise FileNotFoundError(
                f"No orchestrator.yml found in {project_path}. "
                "Create one or use 'wto init' with a task description for dynamic mode."
            )
    else:
        config_path = Path(config_path)

    # Load config file
    with open(config_path) as f:
        if config_path.suffix in [".yml", ".yaml"]:
            raw_data = yaml.safe_load(f)
        else:
            raw_data = json.load(f)

    # Validate with Pydantic
    config = OrchestratorConfig(**raw_data)

    return Config(
        raw=config,
        project_path=project_path,
        config_path=config_path,
    )


def create_default_config(
    name: str = "my-project",
    mode: str = "predefined",
) -> dict[str, Any]:
    """Create a default configuration dictionary."""
    return {
        "version": "1.0",
        "name": name,
        "mode": mode,
        "commands": {
            "install": "npm install",
            "check": "npm run check",
            "test": "npm test",
            "build": "npm run build",
        },
        "git": {
            "worktree_dir": ".worktrees",
            "branch_prefix": "feature/",
            "integration_branch": "feature/integration",
        },
        "approval_gates": [
            {"before": "parallel", "message": "Review task breakdown. Proceed?"},
            {"before": "merge", "message": "Review parallel changes. Ready to merge?"},
            {"before": "pr", "message": "Worktrees cleaned up. Create PR?"},
        ],
        "phases": [],
        "conflict_zones": [],
        "dynamic": {
            "max_parallel_phases": 4,
            "always_conflict": ["**/*.lock", "**/database*.ts"],
        },
    }
