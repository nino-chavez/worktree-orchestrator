"""File ownership validation for conflict prevention."""

from pathlib import Path
from typing import Optional

from ..models.ownership import FileOwnership, OwnershipRule
from .config import Config


def check_file_ownership(
    file_path: str,
    phase_id: str,
    rules: list[dict],
) -> tuple[bool, str]:
    """
    Check if a phase is allowed to modify a file.

    This is a convenience function for quick validation.

    Args:
        file_path: Path to the file (relative to project root)
        phase_id: Phase attempting to modify the file
        rules: List of ownership rule dicts (from state)

    Returns:
        (allowed, reason) tuple
    """
    ownership = FileOwnership.from_rules_list(rules)
    return ownership.check(file_path, phase_id)


class OwnershipValidator:
    """Validates file modifications against ownership rules."""

    def __init__(self, config: Config):
        self.config = config
        self._ownership: Optional[FileOwnership] = None

    @property
    def ownership(self) -> FileOwnership:
        """Get or build ownership rules from config."""
        if self._ownership is None:
            self._ownership = FileOwnership.from_config(
                phases=[p.model_dump() for p in self.config.phases],
                conflict_zones=self.config.conflict_zones,
            )
        return self._ownership

    def check_file(self, file_path: str, phase_id: str) -> tuple[bool, str]:
        """
        Check if a phase can modify a file.

        Returns:
            (allowed, reason) tuple
        """
        return self.ownership.check(file_path, phase_id)

    def validate_files(
        self,
        files: list[str],
        phase_id: str,
    ) -> tuple[bool, list[tuple[str, str]]]:
        """
        Validate multiple files for a phase.

        Returns:
            (all_valid, violations) where violations is list of (file, reason)
        """
        return self.ownership.validate_files(files, phase_id)

    def get_phase_patterns(self, phase_id: str) -> list[str]:
        """Get patterns owned by a phase."""
        return self.ownership.get_owned_patterns(phase_id)

    def get_conflict_patterns(self) -> list[str]:
        """Get conflict zone patterns."""
        return self.ownership.get_conflict_patterns()

    def validate_staged_files(
        self,
        phase_id: str,
        worktree_path: Path,
    ) -> tuple[bool, list[tuple[str, str]]]:
        """
        Validate staged git files for a phase.

        Args:
            phase_id: Phase to validate
            worktree_path: Path to the worktree

        Returns:
            (all_valid, violations) where violations is list of (file, reason)
        """
        import subprocess

        result = subprocess.run(
            ["git", "diff", "--cached", "--name-only"],
            cwd=worktree_path,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            return True, []  # No staged files or error

        files = [f for f in result.stdout.strip().split("\n") if f]
        return self.validate_files(files, phase_id)

    def validate_modified_files(
        self,
        phase_id: str,
        worktree_path: Path,
    ) -> tuple[bool, list[tuple[str, str]]]:
        """
        Validate all modified files (staged + unstaged) for a phase.

        Args:
            phase_id: Phase to validate
            worktree_path: Path to the worktree

        Returns:
            (all_valid, violations) where violations is list of (file, reason)
        """
        import subprocess

        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=worktree_path,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            return True, []

        files = []
        for line in result.stdout.strip().split("\n"):
            if line and len(line) > 3:
                # Handle renamed files (R  old -> new)
                if " -> " in line:
                    files.append(line.split(" -> ")[-1])
                else:
                    files.append(line[3:])

        return self.validate_files(files, phase_id)


def build_ownership_summary(config: Config) -> str:
    """
    Build a human-readable summary of ownership rules.

    Useful for displaying in status output or prompts.
    """
    lines = ["# File Ownership Rules\n"]

    # Phase ownership
    for phase in config.phases:
        if phase.owns:
            lines.append(f"## {phase.name} ({phase.id})")
            for pattern in phase.owns:
                lines.append(f"  - {pattern}")
            lines.append("")

    # Conflict zones
    if config.conflict_zones:
        lines.append("## Conflict Zones (merge phase only)")
        for pattern in config.conflict_zones:
            lines.append(f"  - {pattern}")
        lines.append("")

    return "\n".join(lines)
