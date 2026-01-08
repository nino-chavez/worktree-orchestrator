"""Git worktree management."""

import subprocess
from pathlib import Path
from typing import Optional

from .config import Config


class WorktreeManager:
    """Manages git worktrees for parallel phase execution."""

    def __init__(self, config: Config):
        self.config = config
        self.project_path = config.project_path
        self.worktree_dir = config.worktree_dir

    def setup(self, phase_id: str) -> tuple[bool, str, Optional[Path]]:
        """
        Set up a worktree for a phase.

        Returns:
            (success, message, worktree_path) tuple
        """
        phase = self.config.get_phase(phase_id)
        if not phase:
            return False, f"Phase not found: {phase_id}", None

        # If no worktree specified, phase runs in main project
        if not phase.worktree:
            return True, f"Phase {phase_id} uses main project directory", self.project_path

        worktree_path = self.worktree_dir / phase.worktree
        branch_name = phase.branch or f"{self.config.git.branch_prefix}{phase_id}"

        # Check if worktree already exists
        if worktree_path.exists():
            return True, f"Worktree already exists: {worktree_path}", worktree_path

        # Create worktree directory
        self.worktree_dir.mkdir(parents=True, exist_ok=True)

        # Create worktree with branch
        result = subprocess.run(
            ["git", "worktree", "add", str(worktree_path), "-b", branch_name],
            cwd=self.project_path,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            # Branch might already exist, try without -b
            result = subprocess.run(
                ["git", "worktree", "add", str(worktree_path), branch_name],
                cwd=self.project_path,
                capture_output=True,
                text=True,
            )

            if result.returncode != 0:
                return False, f"Failed to create worktree: {result.stderr}", None

        # Run install command if configured
        if self.config.commands.install:
            install_result = subprocess.run(
                self.config.commands.install,
                shell=True,
                cwd=worktree_path,
                capture_output=True,
                text=True,
            )
            if install_result.returncode != 0:
                return True, f"Worktree created but install failed: {install_result.stderr}", worktree_path

        return True, f"Created worktree: {worktree_path}", worktree_path

    def setup_all(self) -> list[tuple[str, bool, str]]:
        """
        Set up worktrees for all phases that need them.

        Returns:
            List of (phase_id, success, message) tuples
        """
        results = []
        for phase in self.config.phases:
            if phase.worktree:
                success, message, _ = self.setup(phase.id)
                results.append((phase.id, success, message))
        return results

    def remove(self, phase_id: str, force: bool = False) -> tuple[bool, str]:
        """
        Remove a worktree for a phase.

        Returns:
            (success, message) tuple
        """
        phase = self.config.get_phase(phase_id)
        if not phase or not phase.worktree:
            return True, f"Phase {phase_id} has no worktree to remove"

        worktree_path = self.worktree_dir / phase.worktree

        if not worktree_path.exists():
            return True, f"Worktree does not exist: {worktree_path}"

        cmd = ["git", "worktree", "remove", str(worktree_path)]
        if force:
            cmd.append("--force")

        result = subprocess.run(
            cmd,
            cwd=self.project_path,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            return False, f"Failed to remove worktree: {result.stderr}"

        return True, f"Removed worktree: {worktree_path}"

    def remove_all(self, force: bool = False) -> list[tuple[str, bool, str]]:
        """
        Remove all worktrees.

        Returns:
            List of (phase_id, success, message) tuples
        """
        results = []
        for phase in self.config.phases:
            if phase.worktree:
                success, message = self.remove(phase.id, force)
                results.append((phase.id, success, message))
        return results

    def list_worktrees(self) -> list[dict]:
        """
        List all git worktrees in the project.

        Returns:
            List of worktree info dicts
        """
        result = subprocess.run(
            ["git", "worktree", "list", "--porcelain"],
            cwd=self.project_path,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            return []

        worktrees = []
        current = {}

        for line in result.stdout.split("\n"):
            if line.startswith("worktree "):
                if current:
                    worktrees.append(current)
                current = {"path": line[9:]}
            elif line.startswith("HEAD "):
                current["head"] = line[5:]
            elif line.startswith("branch "):
                current["branch"] = line[7:]
            elif line == "bare":
                current["bare"] = True
            elif line == "detached":
                current["detached"] = True

        if current:
            worktrees.append(current)

        return worktrees

    def get_worktree_status(self, phase_id: str) -> dict:
        """
        Get status information for a phase's worktree.

        Returns:
            Dict with git status, recent commits, and branch info
        """
        worktree_path = self.config.get_worktree_path(phase_id)
        if not worktree_path or not worktree_path.exists():
            return {"error": f"Worktree not found for phase: {phase_id}"}

        status = {}

        # Git status
        result = subprocess.run(
            ["git", "status", "--short"],
            cwd=worktree_path,
            capture_output=True,
            text=True,
        )
        status["changes"] = result.stdout.strip() or "Clean"

        # Current branch
        result = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=worktree_path,
            capture_output=True,
            text=True,
        )
        status["branch"] = result.stdout.strip()

        # Recent commits
        result = subprocess.run(
            ["git", "log", "--oneline", "-5"],
            cwd=worktree_path,
            capture_output=True,
            text=True,
        )
        status["recent_commits"] = result.stdout.strip().split("\n") if result.stdout.strip() else []

        # Ahead/behind main
        result = subprocess.run(
            ["git", "rev-list", "--left-right", "--count", f"main...HEAD"],
            cwd=worktree_path,
            capture_output=True,
            text=True,
        )
        if result.returncode == 0 and result.stdout.strip():
            parts = result.stdout.strip().split()
            if len(parts) == 2:
                status["behind_main"] = int(parts[0])
                status["ahead_of_main"] = int(parts[1])

        return status

    def run_command(
        self,
        phase_id: str,
        command: str,
        timeout: int = 300,
    ) -> tuple[int, str, str]:
        """
        Run a command in a phase's worktree.

        Returns:
            (return_code, stdout, stderr) tuple
        """
        worktree_path = self.config.get_worktree_path(phase_id)
        if not worktree_path:
            return -1, "", f"Worktree not found for phase: {phase_id}"

        try:
            result = subprocess.run(
                command,
                shell=True,
                cwd=worktree_path,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return result.returncode, result.stdout, result.stderr
        except subprocess.TimeoutExpired:
            return -1, "", f"Command timed out after {timeout}s"
        except Exception as e:
            return -1, "", f"Error: {e}"

    def run_check(self, phase_id: str) -> tuple[bool, str]:
        """
        Run the project's check command in a phase's worktree.

        Returns:
            (success, output) tuple
        """
        if not self.config.commands.check:
            return True, "No check command configured"

        code, stdout, stderr = self.run_command(phase_id, self.config.commands.check)
        output = f"{stdout}\n{stderr}".strip()

        return code == 0, output

    def run_test(self, phase_id: str, pattern: str = "") -> tuple[bool, str]:
        """
        Run tests in a phase's worktree.

        Returns:
            (success, output) tuple
        """
        if not self.config.commands.test:
            return True, "No test command configured"

        cmd = self.config.commands.test
        if pattern:
            cmd += f" -- --grep '{pattern}'"

        code, stdout, stderr = self.run_command(phase_id, cmd)
        output = f"{stdout}\n{stderr}".strip()

        return code == 0, output


class GitOperations:
    """Git operations for merge and integration."""

    def __init__(self, project_path: Path, integration_branch: str):
        self.project_path = project_path
        self.integration_branch = integration_branch

    def ensure_integration_branch(self) -> tuple[bool, str]:
        """
        Ensure the integration branch exists and is checked out.

        Returns:
            (success, message) tuple
        """
        # Try to checkout existing branch
        result = subprocess.run(
            ["git", "checkout", self.integration_branch],
            cwd=self.project_path,
            capture_output=True,
            text=True,
        )

        if result.returncode == 0:
            return True, f"Checked out {self.integration_branch}"

        # Create new branch
        result = subprocess.run(
            ["git", "checkout", "-b", self.integration_branch],
            cwd=self.project_path,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            return False, f"Failed to create integration branch: {result.stderr}"

        return True, f"Created and checked out {self.integration_branch}"

    def merge_branch(self, branch_name: str) -> tuple[bool, str]:
        """
        Merge a branch into the current branch.

        Returns:
            (success, message) tuple
        """
        result = subprocess.run(
            ["git", "merge", branch_name, "--no-edit"],
            cwd=self.project_path,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            # Check for conflicts
            status = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=self.project_path,
                capture_output=True,
                text=True,
            )
            if "UU" in status.stdout or "AA" in status.stdout:
                return False, f"Merge conflict:\n{status.stdout}"
            return False, f"Merge failed: {result.stderr}"

        return True, f"Successfully merged {branch_name}"

    def abort_merge(self) -> tuple[bool, str]:
        """Abort an in-progress merge."""
        result = subprocess.run(
            ["git", "merge", "--abort"],
            cwd=self.project_path,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            return False, f"Failed to abort merge: {result.stderr}"

        return True, "Merge aborted"

    def get_staged_files(self) -> list[str]:
        """Get list of staged files."""
        result = subprocess.run(
            ["git", "diff", "--cached", "--name-only"],
            cwd=self.project_path,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            return []

        return [f for f in result.stdout.strip().split("\n") if f]

    def get_modified_files(self) -> list[str]:
        """Get list of modified files (staged and unstaged)."""
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=self.project_path,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            return []

        files = []
        for line in result.stdout.strip().split("\n"):
            if line and len(line) > 3:
                files.append(line[3:])

        return files

    def commit(self, message: str, files: Optional[list[str]] = None) -> tuple[bool, str]:
        """
        Create a commit.

        Args:
            message: Commit message
            files: Files to stage (None = commit staged files)

        Returns:
            (success, message) tuple
        """
        # Stage files if provided
        if files:
            for file in files:
                result = subprocess.run(
                    ["git", "add", file],
                    cwd=self.project_path,
                    capture_output=True,
                    text=True,
                )
                if result.returncode != 0:
                    return False, f"Failed to stage {file}: {result.stderr}"

        # Commit
        result = subprocess.run(
            ["git", "commit", "-m", message],
            cwd=self.project_path,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            return False, f"Commit failed: {result.stderr}"

        return True, f"Committed: {message}"
