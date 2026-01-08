"""
Worktree Orchestrator (WTO) - Coordinate parallel AI agent development.

A project-agnostic tool that:
- Sets up git worktrees for parallel development
- Tracks checkpoint progress across phases
- Validates file ownership to prevent merge conflicts
- Handles the merge process
- Generates context prompts for AI agents

Usage:
    wto init                  # Initialize from orchestrator.yml
    wto init "task desc"      # Dynamic mode: AI generates phases
    wto status                # Show progress
    wto start <phase>         # Start working on a phase
    wto checkpoint <id>       # Mark checkpoint complete
    wto validate [phase]      # Check file ownership
    wto merge                 # Merge parallel branches
    wto cleanup               # Remove worktrees
    wto pr                    # Create pull request
    wto prompt <phase>        # Generate AI agent prompt
"""

__version__ = "0.1.0"
