"""File ownership models for conflict prevention."""

from dataclasses import dataclass
from fnmatch import fnmatch
from typing import Optional


@dataclass
class OwnershipRule:
    """A file ownership rule."""
    pattern: str  # Glob pattern
    owner: str    # Phase ID or "conflict"
    locked: bool = True

    def matches(self, file_path: str) -> bool:
        """Check if a file path matches this rule's pattern."""
        return fnmatch(file_path, self.pattern)

    def to_dict(self) -> dict:
        return {
            "pattern": self.pattern,
            "owner": self.owner,
            "locked": self.locked,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "OwnershipRule":
        return cls(
            pattern=data["pattern"],
            owner=data["owner"],
            locked=data.get("locked", True),
        )


class FileOwnership:
    """Validates file ownership for phases."""

    CONFLICT_OWNER = "conflict"

    def __init__(self, rules: list[OwnershipRule]):
        self.rules = rules

    @classmethod
    def from_config(
        cls,
        phases: list[dict],
        conflict_zones: list[str],
    ) -> "FileOwnership":
        """Build ownership rules from config."""
        rules = []

        # Add phase ownership rules
        for phase in phases:
            phase_id = phase["id"]
            for pattern in phase.get("owns", []):
                rules.append(OwnershipRule(
                    pattern=pattern,
                    owner=phase_id,
                    locked=True,
                ))

        # Add conflict zones
        for pattern in conflict_zones:
            rules.append(OwnershipRule(
                pattern=pattern,
                owner=cls.CONFLICT_OWNER,
                locked=True,
            ))

        return cls(rules)

    def check(self, file_path: str, phase_id: str) -> tuple[bool, str]:
        """
        Check if a phase is allowed to modify a file.

        Returns:
            (allowed, reason) tuple
        """
        for rule in self.rules:
            if rule.matches(file_path):
                if rule.owner == phase_id:
                    return True, f"File owned by {phase_id}"
                if rule.owner == self.CONFLICT_OWNER:
                    return False, "File is in CONFLICT ZONE (merge phase only)"
                if rule.locked:
                    return False, f"File owned by {rule.owner}, not {phase_id}"

        # No matching rule = allowed (unowned file)
        return True, "No ownership rule, modification allowed"

    def validate_files(
        self,
        files: list[str],
        phase_id: str,
    ) -> tuple[bool, list[tuple[str, str]]]:
        """
        Validate a list of files for a phase.

        Returns:
            (all_valid, violations) where violations is list of (file, reason)
        """
        violations = []
        for file_path in files:
            allowed, reason = self.check(file_path, phase_id)
            if not allowed:
                violations.append((file_path, reason))

        return len(violations) == 0, violations

    def get_owned_patterns(self, phase_id: str) -> list[str]:
        """Get all patterns owned by a phase."""
        return [rule.pattern for rule in self.rules if rule.owner == phase_id]

    def get_conflict_patterns(self) -> list[str]:
        """Get all conflict zone patterns."""
        return [rule.pattern for rule in self.rules if rule.owner == self.CONFLICT_OWNER]

    def to_rules_list(self) -> list[dict]:
        """Convert to list of dicts for serialization."""
        return [rule.to_dict() for rule in self.rules]

    @classmethod
    def from_rules_list(cls, rules_list: list[dict]) -> "FileOwnership":
        """Create from list of dicts."""
        rules = [OwnershipRule.from_dict(r) for r in rules_list]
        return cls(rules)
