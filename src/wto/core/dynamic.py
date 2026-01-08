"""Dynamic mode - AI-generated phase breakdown."""

import json
from pathlib import Path
from typing import Optional

from ..models.phase import Phase, Checkpoint, PhaseStatus


DEFAULT_ANALYSIS_PROMPT = """
You are a software architecture expert. Analyze the following task and create a parallel execution plan.

## Task Description
{task_description}

## Project Context
- Project path: {project_path}
- Stack: {stack_hint}

## Your Task
Break this task into independent phases that can be executed in parallel by separate AI agents.

Requirements:
1. **Identify Independent Work Streams**: Find parts of the task that don't share files
2. **Define File Ownership**: Each phase owns specific file patterns (glob syntax)
3. **List Checkpoints**: 2-4 milestones per phase
4. **Identify Conflict Zones**: Files that multiple phases might touch (these go in conflict_zones)

## Output Format
Return a JSON object with this structure:

```json
{{
  "name": "feature-name",
  "phases": [
    {{
      "id": "phase-id",
      "name": "Phase Name",
      "description": "What this phase accomplishes",
      "worktree": "phase-id",
      "branch": "feature/phase-id",
      "owns": ["src/lib/feature/**", "tests/feature/**"],
      "checkpoints": [
        {{"id": "phase.1", "description": "First milestone"}},
        {{"id": "phase.2", "description": "Second milestone"}}
      ],
      "context": ["docs/RELEVANT.md"]
    }}
  ],
  "conflict_zones": ["src/lib/types/*.ts", "package-lock.json"],
  "integration_notes": "Any notes about merging these phases"
}}
```

## Guidelines
- Max 4 parallel phases
- Each phase should take 1-4 hours of focused work
- Err on the side of smaller, focused phases
- Common conflict zones: lock files, generated types, shared configs
- Consider database migrations carefully - they often conflict

Analyze the task and return ONLY the JSON output.
"""


class DynamicAnalyzer:
    """Analyzes tasks and generates phase breakdowns using AI."""

    def __init__(
        self,
        project_path: Path,
        api_key: Optional[str] = None,
        model: str = "claude-sonnet-4-20250514",
    ):
        self.project_path = project_path
        self.api_key = api_key
        self.model = model

    def analyze_task(
        self,
        task_description: str,
        stack_hint: str = "unknown",
        custom_prompt: Optional[str] = None,
    ) -> dict:
        """
        Analyze a task and generate phase breakdown.

        Args:
            task_description: Natural language task description
            stack_hint: Technology stack hint (e.g., "sveltekit-supabase")
            custom_prompt: Optional custom analysis prompt

        Returns:
            Dict with phases, conflict_zones, etc.
        """
        prompt_template = custom_prompt or DEFAULT_ANALYSIS_PROMPT
        prompt = prompt_template.format(
            task_description=task_description,
            project_path=str(self.project_path),
            stack_hint=stack_hint,
        )

        # Try to use Anthropic API
        try:
            from anthropic import Anthropic

            client = Anthropic(api_key=self.api_key) if self.api_key else Anthropic()

            message = client.messages.create(
                model=self.model,
                max_tokens=4096,
                messages=[
                    {"role": "user", "content": prompt}
                ],
            )

            # Extract JSON from response
            response_text = message.content[0].text
            return self._parse_response(response_text)

        except ImportError:
            raise RuntimeError(
                "anthropic package not installed. "
                "Install with: pip install anthropic"
            )
        except Exception as e:
            raise RuntimeError(f"API call failed: {e}")

    def _parse_response(self, response_text: str) -> dict:
        """Parse JSON from AI response."""
        # Try to extract JSON from code blocks
        if "```json" in response_text:
            start = response_text.index("```json") + 7
            end = response_text.index("```", start)
            json_str = response_text[start:end].strip()
        elif "```" in response_text:
            start = response_text.index("```") + 3
            end = response_text.index("```", start)
            json_str = response_text[start:end].strip()
        else:
            json_str = response_text.strip()

        try:
            return json.loads(json_str)
        except json.JSONDecodeError as e:
            raise ValueError(f"Failed to parse AI response as JSON: {e}")

    def generate_config(
        self,
        task_description: str,
        stack_hint: str = "unknown",
    ) -> dict:
        """
        Generate a complete orchestrator config from task description.

        Returns:
            Dict suitable for YAML serialization
        """
        analysis = self.analyze_task(task_description, stack_hint)

        # Build config structure
        config = {
            "version": "1.0",
            "name": analysis.get("name", "dynamic-task"),
            "mode": "dynamic",
            "commands": self._detect_commands(),
            "git": {
                "worktree_dir": ".worktrees",
                "branch_prefix": "feature/",
                "integration_branch": "feature/integration",
            },
            "approval_gates": [
                {"before": "parallel", "message": "Review generated phases. Proceed?"},
                {"before": "merge", "message": "Ready to merge?"},
            ],
            "phases": analysis.get("phases", []),
            "conflict_zones": analysis.get("conflict_zones", []),
            "dynamic": {
                "task_description": task_description,
                "integration_notes": analysis.get("integration_notes", ""),
            },
        }

        return config

    def _detect_commands(self) -> dict:
        """Auto-detect project commands from package files."""
        commands = {
            "install": "npm install",
            "check": "npm run check",
            "test": "npm test",
            "build": "npm run build",
        }

        # Check for package.json
        pkg_json = self.project_path / "package.json"
        if pkg_json.exists():
            try:
                with open(pkg_json) as f:
                    pkg = json.load(f)
                    scripts = pkg.get("scripts", {})

                    if "check" in scripts:
                        commands["check"] = "npm run check"
                    elif "lint" in scripts:
                        commands["check"] = "npm run lint"
                    elif "typecheck" in scripts:
                        commands["check"] = "npm run typecheck"

                    if "test" in scripts:
                        commands["test"] = "npm test"

            except (json.JSONDecodeError, IOError):
                pass

        # Check for pyproject.toml
        pyproject = self.project_path / "pyproject.toml"
        if pyproject.exists():
            commands = {
                "install": "pip install -e .",
                "check": "mypy .",
                "test": "pytest",
                "build": "python -m build",
            }

        # Check for Cargo.toml
        cargo = self.project_path / "Cargo.toml"
        if cargo.exists():
            commands = {
                "install": "cargo build",
                "check": "cargo check",
                "test": "cargo test",
                "build": "cargo build --release",
            }

        return commands


def detect_stack(project_path: Path) -> str:
    """Detect the technology stack of a project."""
    indicators = {
        "sveltekit": ["svelte.config.js", "svelte.config.ts"],
        "nextjs": ["next.config.js", "next.config.ts", "next.config.mjs"],
        "nuxt": ["nuxt.config.js", "nuxt.config.ts"],
        "remix": ["remix.config.js"],
        "astro": ["astro.config.mjs", "astro.config.js"],
        "fastapi": ["main.py"],
        "django": ["manage.py"],
        "rails": ["Gemfile", "config/routes.rb"],
        "rust": ["Cargo.toml"],
        "go": ["go.mod"],
    }

    # Check for Supabase
    has_supabase = (project_path / "supabase").exists()

    # Check for Prisma
    has_prisma = (project_path / "prisma").exists()

    for stack, files in indicators.items():
        for file in files:
            if (project_path / file).exists():
                suffix = ""
                if has_supabase:
                    suffix = "-supabase"
                elif has_prisma:
                    suffix = "-prisma"
                return f"{stack}{suffix}"

    return "unknown"
