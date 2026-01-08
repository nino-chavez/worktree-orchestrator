"""Worktree Orchestrator CLI."""

import click
from pathlib import Path
from typing import Optional

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.markdown import Markdown

from .core.config import Config, load_config
from .core.state import StateManager
from .core.worktree import WorktreeManager, GitOperations
from .core.ownership import OwnershipValidator, build_ownership_summary
from .models.phase import PhaseStatus

console = Console()


def get_config(project_path: Optional[str] = None) -> Config:
    """Load configuration with error handling."""
    try:
        return load_config(Path(project_path) if project_path else None)
    except FileNotFoundError as e:
        console.print(f"[red]Error:[/red] {e}")
        raise SystemExit(1)


@click.group()
@click.version_option()
def main():
    """Worktree Orchestrator - Coordinate parallel AI development."""
    pass


@main.command()
@click.option("--project", "-p", help="Project path (default: current directory)")
@click.option("--task", "-t", help="Task description (for dynamic mode)")
def init(project: Optional[str], task: Optional[str]):
    """Initialize orchestrator state from configuration."""
    config = get_config(project)
    state_mgr = StateManager(config)
    worktree_mgr = WorktreeManager(config)

    if state_mgr.state_file.exists():
        if not click.confirm("State file exists. Reinitialize?"):
            console.print("[yellow]Cancelled[/yellow]")
            return

    # Initialize state
    state = state_mgr.initialize()
    console.print(f"[green]✓[/green] Initialized state for [bold]{config.name}[/bold]")

    # Show phases
    table = Table(title="Phases")
    table.add_column("ID", style="cyan")
    table.add_column("Name")
    table.add_column("Worktree")
    table.add_column("Checkpoints")

    for phase in config.phases:
        cp_count = len(phase.checkpoints)
        worktree = phase.worktree or "(main)"
        table.add_row(phase.id, phase.name, worktree, str(cp_count))

    console.print(table)

    # Set up worktrees
    console.print("\n[bold]Setting up worktrees...[/bold]")
    results = worktree_mgr.setup_all()
    for phase_id, success, message in results:
        icon = "✓" if success else "✗"
        color = "green" if success else "red"
        console.print(f"[{color}]{icon}[/{color}] {phase_id}: {message}")


@main.command()
@click.option("--project", "-p", help="Project path")
def status(project: Optional[str]):
    """Show orchestrator status and progress."""
    config = get_config(project)
    state_mgr = StateManager(config)

    state = state_mgr.state
    console.print(Panel(f"[bold]{config.name}[/bold] - Stage: [cyan]{state.execution_stage}[/cyan]"))

    # Phase status table
    table = Table(title="Phase Progress")
    table.add_column("Phase", style="cyan")
    table.add_column("Status")
    table.add_column("Progress")
    table.add_column("Worktree")

    for phase_id, phase_state in state.phases.items():
        phase_config = config.get_phase(phase_id)
        if not phase_config:
            continue

        # Status styling
        status_styles = {
            PhaseStatus.PENDING: "[dim]pending[/dim]",
            PhaseStatus.IN_PROGRESS: "[yellow]in progress[/yellow]",
            PhaseStatus.COMPLETE: "[green]complete[/green]",
            PhaseStatus.BLOCKED: "[red]blocked[/red]",
            PhaseStatus.FAILED: "[red]failed[/red]",
        }
        status_str = status_styles.get(phase_state.status, str(phase_state.status))

        # Progress
        completed, total = state_mgr.get_progress(phase_id)
        progress = f"{completed}/{total}"
        if total > 0:
            pct = int((completed / total) * 100)
            progress += f" ({pct}%)"

        worktree = phase_config.worktree or "(main)"

        table.add_row(phase_config.name, status_str, progress, worktree)

    console.print(table)

    # Show next checkpoint for each in-progress phase
    console.print("\n[bold]Next Checkpoints:[/bold]")
    for phase_id, phase_state in state.phases.items():
        if phase_state.status == PhaseStatus.IN_PROGRESS:
            next_cp = state_mgr.get_next_checkpoint(phase_id)
            if next_cp:
                console.print(f"  [cyan]{phase_id}[/cyan]: {next_cp['id']} - {next_cp['description']}")


@main.command()
@click.argument("phase_id")
@click.option("--project", "-p", help="Project path")
def start(phase_id: str, project: Optional[str]):
    """Start working on a phase (navigate to worktree, show prompt)."""
    config = get_config(project)
    state_mgr = StateManager(config)
    worktree_mgr = WorktreeManager(config)

    phase_config = config.get_phase(phase_id)
    if not phase_config:
        console.print(f"[red]Phase not found:[/red] {phase_id}")
        return

    phase_state = state_mgr.state.phases.get(phase_id)
    if not phase_state:
        console.print(f"[red]Phase state not found:[/red] {phase_id}")
        return

    # Update status to in progress
    state_mgr.set_phase_status(phase_id, PhaseStatus.IN_PROGRESS)

    # Get worktree path
    worktree_path = config.get_worktree_path(phase_id)

    console.print(Panel(f"[bold]{phase_config.name}[/bold]"))
    console.print(f"[dim]Worktree:[/dim] {worktree_path}")
    console.print(f"[dim]Branch:[/dim] {phase_config.branch}")

    # Show checkpoints
    console.print("\n[bold]Checkpoints:[/bold]")
    for cp in phase_state.checkpoints:
        status_icon = "✓" if cp.get("completed_at") else "○"
        color = "green" if cp.get("completed_at") else "dim"
        console.print(f"  [{color}]{status_icon} {cp['id']}[/{color}]: {cp['description']}")

    # Show owned files
    if phase_config.owns:
        console.print("\n[bold]Owned Files:[/bold]")
        for pattern in phase_config.owns:
            console.print(f"  - {pattern}")

    # Show context files
    if phase_config.context:
        console.print("\n[bold]Context Files:[/bold]")
        for ctx in phase_config.context:
            console.print(f"  - {ctx}")

    console.print(f"\n[green]cd {worktree_path}[/green] to start working")


@main.command()
@click.argument("checkpoint_id")
@click.option("--project", "-p", help="Project path")
@click.option("--notes", "-n", help="Optional notes")
def checkpoint(checkpoint_id: str, project: Optional[str], notes: Optional[str]):
    """Mark a checkpoint as complete."""
    config = get_config(project)
    state_mgr = StateManager(config)

    # Get current commit SHA
    import subprocess
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=config.project_path,
        capture_output=True,
        text=True,
    )
    commit_sha = result.stdout.strip() if result.returncode == 0 else None

    success, message = state_mgr.complete_checkpoint(checkpoint_id, commit_sha, notes)

    if success:
        console.print(f"[green]✓[/green] {message}")

        # Show next checkpoint
        for phase_id, phase_state in state_mgr.state.phases.items():
            for cp in phase_state.checkpoints:
                if cp["id"] == checkpoint_id:
                    next_cp = state_mgr.get_next_checkpoint(phase_id)
                    if next_cp:
                        console.print(f"\n[bold]Next:[/bold] {next_cp['id']} - {next_cp['description']}")
                    else:
                        console.print(f"\n[green]Phase {phase_id} complete![/green]")
                    break
    else:
        console.print(f"[red]✗[/red] {message}")


@main.command()
@click.option("--project", "-p", help="Project path")
@click.option("--phase", help="Validate specific phase")
def validate(project: Optional[str], phase: Optional[str]):
    """Validate staged files against ownership rules."""
    config = get_config(project)
    validator = OwnershipValidator(config)

    if phase:
        phases_to_check = [phase]
    else:
        phases_to_check = [p.id for p in config.phases]

    all_valid = True

    for phase_id in phases_to_check:
        worktree_path = config.get_worktree_path(phase_id)
        if not worktree_path:
            continue

        valid, violations = validator.validate_staged_files(phase_id, worktree_path)

        if violations:
            all_valid = False
            console.print(f"\n[red]Violations in {phase_id}:[/red]")
            for file, reason in violations:
                console.print(f"  ✗ {file}: {reason}")
        else:
            console.print(f"[green]✓[/green] {phase_id}: No violations")

    if all_valid:
        console.print("\n[green]All files valid![/green]")
    else:
        console.print("\n[red]Ownership violations detected![/red]")
        raise SystemExit(1)


@main.command()
@click.option("--project", "-p", help="Project path")
@click.option("--phase", help="Merge specific phase only")
def merge(project: Optional[str], phase: Optional[str]):
    """Merge parallel branches into integration branch."""
    config = get_config(project)
    state_mgr = StateManager(config)
    git_ops = GitOperations(config.project_path, config.git.integration_branch)

    # Check approval gate
    if state_mgr.needs_approval("merge"):
        for gate in config.approval_gates:
            if gate.before == "merge":
                if not click.confirm(gate.message):
                    console.print("[yellow]Merge cancelled[/yellow]")
                    return
                state_mgr.complete_approval_gate("merge")
                break

    # Ensure integration branch exists
    success, message = git_ops.ensure_integration_branch()
    if not success:
        console.print(f"[red]Error:[/red] {message}")
        return
    console.print(f"[green]✓[/green] {message}")

    # Get phases to merge
    if phase:
        phases_to_merge = [phase]
    else:
        phases_to_merge = state_mgr.state.merge_order

    # Merge each phase
    for phase_id in phases_to_merge:
        if phase_id in state_mgr.state.merged_phases:
            console.print(f"[dim]{phase_id}: Already merged[/dim]")
            continue

        phase_config = config.get_phase(phase_id)
        if not phase_config:
            continue

        branch = phase_config.branch
        if not branch:
            continue

        console.print(f"Merging [cyan]{branch}[/cyan]...")
        success, message = git_ops.merge_branch(branch)

        if success:
            console.print(f"[green]✓[/green] {message}")
            state_mgr.mark_merged(phase_id)
        else:
            console.print(f"[red]✗[/red] {message}")
            console.print("[yellow]Resolve conflicts and run 'wto merge' again[/yellow]")
            return

    # Update stage
    state_mgr.set_execution_stage("serial")
    console.print("\n[green]All branches merged![/green]")


@main.command()
@click.option("--project", "-p", help="Project path")
@click.option("--force", is_flag=True, help="Force removal")
def cleanup(project: Optional[str], force: bool):
    """Remove worktrees and clean up."""
    config = get_config(project)
    state_mgr = StateManager(config)
    worktree_mgr = WorktreeManager(config)

    # Check all parallel phases complete
    if not state_mgr.all_parallel_complete():
        console.print("[yellow]Warning: Not all parallel phases are complete[/yellow]")
        if not force and not click.confirm("Continue anyway?"):
            return

    # Remove worktrees
    console.print("[bold]Removing worktrees...[/bold]")
    results = worktree_mgr.remove_all(force=force)
    for phase_id, success, message in results:
        icon = "✓" if success else "✗"
        color = "green" if success else "red"
        console.print(f"[{color}]{icon}[/{color}] {phase_id}: {message}")

    # Clean up ephemeral docs
    if state_mgr.state.ephemeral_docs:
        console.print("\n[bold]Ephemeral docs to review:[/bold]")
        for doc in state_mgr.state.ephemeral_docs:
            console.print(f"  - {doc}")
        console.print(f"[dim]{config.cleanup.message}[/dim]")

    state_mgr.set_execution_stage("cleanup")
    console.print("\n[green]Cleanup complete![/green]")


@main.command()
@click.argument("phase_id")
@click.option("--project", "-p", help="Project path")
def prompt(phase_id: str, project: Optional[str]):
    """Generate Claude Code prompt for a phase."""
    config = get_config(project)
    state_mgr = StateManager(config)

    phase_config = config.get_phase(phase_id)
    if not phase_config:
        console.print(f"[red]Phase not found:[/red] {phase_id}")
        return

    phase_state = state_mgr.state.phases.get(phase_id)

    # Build prompt
    prompt_lines = [
        f"# {phase_config.name}",
        "",
        f"**Phase ID:** {phase_id}",
        f"**Branch:** {phase_config.branch}",
        "",
    ]

    if phase_config.description:
        prompt_lines.extend([
            "## Description",
            phase_config.description,
            "",
        ])

    # Checkpoints
    prompt_lines.append("## Checkpoints")
    if phase_state:
        for cp in phase_state.checkpoints:
            status = "✓" if cp.get("completed_at") else "○"
            prompt_lines.append(f"- [{status}] **{cp['id']}**: {cp['description']}")
    prompt_lines.append("")

    # Owned files
    if phase_config.owns:
        prompt_lines.append("## Owned Files (safe to modify)")
        for pattern in phase_config.owns:
            prompt_lines.append(f"- `{pattern}`")
        prompt_lines.append("")

    # Conflict zones
    if config.conflict_zones:
        prompt_lines.append("## ⚠️ Conflict Zones (DO NOT MODIFY)")
        for pattern in config.conflict_zones:
            prompt_lines.append(f"- `{pattern}`")
        prompt_lines.append("")

    # Context files
    if phase_config.context:
        prompt_lines.append("## Context Files")
        for ctx in phase_config.context:
            prompt_lines.append(f"- `{ctx}`")
        prompt_lines.append("")

    # Commands
    prompt_lines.extend([
        "## Commands",
        f"- Check: `{config.commands.check}`",
        f"- Test: `{config.commands.test}`",
        f"- Mark complete: `wto checkpoint <checkpoint_id>`",
        "",
    ])

    prompt_text = "\n".join(prompt_lines)
    console.print(Markdown(prompt_text))


@main.command()
@click.option("--project", "-p", help="Project path")
def rules(project: Optional[str]):
    """Show file ownership rules."""
    config = get_config(project)
    summary = build_ownership_summary(config)
    console.print(Markdown(summary))


@main.command()
@click.option("--project", "-p", help="Project path")
def reset(project: Optional[str]):
    """Reset orchestrator state (keeps worktrees)."""
    config = get_config(project)
    state_mgr = StateManager(config)

    if not click.confirm("This will reset all progress. Continue?"):
        console.print("[yellow]Cancelled[/yellow]")
        return

    state_mgr.reset()
    console.print("[green]State reset![/green]")


if __name__ == "__main__":
    main()
