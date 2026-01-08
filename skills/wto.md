# Worktree Orchestrator Skill

Use this skill to coordinate parallel AI development across git worktrees.

## Commands

### /wto init
Initialize orchestrator from `orchestrator.yml` configuration.
- Creates state file (`.wto-state.json`)
- Sets up git worktrees for each phase
- Runs `npm install` in each worktree

### /wto status
Show current progress across all phases.
- Phase status (pending/in-progress/complete)
- Checkpoint progress
- Next actions

### /wto start <phase-id>
Start working on a specific phase.
- Shows phase details and checkpoints
- Displays owned file patterns
- Lists context files

### /wto checkpoint <checkpoint-id>
Mark a checkpoint as complete.
- Records completion timestamp
- Advances to next checkpoint
- Updates phase status

### /wto validate
Validate staged files against ownership rules.
- Checks that modified files match phase ownership
- Reports violations
- Blocks commits to files owned by other phases

### /wto merge
Merge parallel branches into integration branch.
- Checks approval gate
- Merges branches in order
- Reports conflicts

### /wto cleanup
Remove worktrees after merge.
- Removes all phase worktrees
- Lists ephemeral docs to review

### /wto prompt <phase-id>
Generate a prompt for working on a phase.
- Phase description and checkpoints
- Owned file patterns
- Conflict zones to avoid

## Workflow

1. **Setup**: Create `orchestrator.yml` defining phases
2. **Init**: Run `/wto init` to create worktrees
3. **Work**: `/wto start <phase>` then implement checkpoints
4. **Track**: `/wto checkpoint <id>` as you complete milestones
5. **Validate**: `/wto validate` before committing
6. **Merge**: `/wto merge` when all parallel phases complete
7. **Cleanup**: `/wto cleanup` to remove worktrees

## File Ownership

Each phase declares file patterns it owns:
- Phase can only modify files matching its patterns
- Conflict zones are off-limits to all phases
- Use `/wto validate` to check before committing

## Example Config

```yaml
phases:
  - id: "auth"
    name: "Authentication"
    worktree: "auth"
    branch: "feature/auth"
    owns:
      - "src/lib/auth/**"
      - "migrations/*auth*"
    checkpoints:
      - id: "auth.1"
        description: "Create auth schema"

conflict_zones:
  - "src/lib/types/database*.ts"
```
