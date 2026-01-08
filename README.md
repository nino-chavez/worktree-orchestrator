# Worktree Orchestrator (WTO)

A project-agnostic tool for coordinating parallel AI agent development across git worktrees. Enables divide-and-conquer workflows where multiple AI agents work on independent tasks simultaneously without file conflicts.

## Features

- **Parallel Execution**: Run multiple AI agents on separate git worktrees
- **File Ownership**: Prevent conflicts with pattern-based ownership rules
- **Checkpoint Tracking**: Track progress through predefined milestones
- **Merge Coordination**: Safely merge parallel branches with conflict detection
- **Approval Gates**: Human-in-the-loop confirmation at critical stages

## Installation

```bash
pip install worktree-orchestrator
```

Or install from source:

```bash
cd worktree-orchestrator
pip install -e .
```

## Quick Start

### 1. Create Configuration

Create `orchestrator.yml` in your project root:

```yaml
version: "1.0"
name: "my-feature"
mode: "predefined"

commands:
  install: "npm install"
  check: "npm run check"
  test: "npm test"

git:
  worktree_dir: ".worktrees"
  branch_prefix: "feature/"
  integration_branch: "feature/integration"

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
      - id: "auth.2"
        description: "Implement auth service"

  - id: "api"
    name: "API Layer"
    worktree: "api"
    branch: "feature/api"
    owns:
      - "src/routes/api/**"
    checkpoints:
      - id: "api.1"
        description: "Define endpoints"

conflict_zones:
  - "src/lib/types/database*.ts"
  - "package-lock.json"
```

### 2. Initialize

```bash
wto init
```

This creates the state file and sets up worktrees.

### 3. Start a Phase

```bash
wto start auth
```

Navigate to the worktree and see checkpoints.

### 4. Work and Track Progress

```bash
# After completing checkpoint auth.1
wto checkpoint auth.1

# Validate your changes don't violate ownership
wto validate
```

### 5. Merge When Ready

```bash
wto merge
```

## CLI Commands

| Command | Description |
|---------|-------------|
| `wto init` | Initialize state and create worktrees |
| `wto status` | Show progress across all phases |
| `wto start <phase>` | Start working on a phase |
| `wto checkpoint <id>` | Mark checkpoint complete |
| `wto validate` | Check files against ownership rules |
| `wto merge` | Merge parallel branches |
| `wto cleanup` | Remove worktrees |
| `wto prompt <phase>` | Generate AI agent prompt |
| `wto rules` | Show ownership rules |
| `wto reset` | Reset state (keeps worktrees) |

## Configuration Reference

### Top-Level Fields

| Field | Type | Description |
|-------|------|-------------|
| `version` | string | Config version (currently "1.0") |
| `name` | string | Project/feature name |
| `mode` | string | "predefined" or "dynamic" |

### Commands

```yaml
commands:
  install: "npm install"    # Run in new worktrees
  check: "npm run check"    # Type checking
  test: "npm test"          # Test suite
  build: "npm run build"    # Build command
```

### Git Settings

```yaml
git:
  worktree_dir: ".worktrees"           # Where to create worktrees
  branch_prefix: "feature/"             # Prefix for branches
  integration_branch: "feature/main"    # Merge target
```

### Phases

```yaml
phases:
  - id: "phase-id"           # Unique identifier
    name: "Phase Name"       # Human-readable name
    description: "..."       # Optional description
    worktree: "dirname"      # Worktree directory (null = main)
    branch: "feature/xyz"    # Git branch
    group: "parallel-1"      # Execution group
    depends_on: []           # Phase dependencies
    owns:                    # File patterns this phase owns
      - "src/lib/feature/**"
    checkpoints:             # Progress milestones
      - id: "phase.1"
        description: "First step"
    context:                 # Reference files for AI
      - "docs/SPEC.md"
```

### Conflict Zones

Files that no phase can modify (resolved during merge):

```yaml
conflict_zones:
  - "src/lib/types/database*.ts"
  - "**/*.lock"
```

### Approval Gates

```yaml
approval_gates:
  - before: "parallel"
    message: "Review task breakdown. Proceed?"
  - before: "merge"
    message: "Ready to merge parallel branches?"
  - before: "pr"
    message: "Create pull request?"
```

## File Ownership

WTO uses glob patterns to enforce file ownership:

- Each phase declares patterns it `owns`
- Validation (`wto validate`) checks staged files
- Violations block commits in owned patterns
- Conflict zones are off-limits to all phases

Example patterns:
```yaml
owns:
  - "src/lib/auth/**"          # All files in auth directory
  - "migrations/*auth*.sql"    # Auth-related migrations
  - "src/routes/(auth)/**"     # Auth route group
```

## Workflow

### Parallel Development

```
                    ┌─────────────────┐
                    │  orchestrator   │
                    │     .yml        │
                    └────────┬────────┘
                             │
                    ┌────────▼────────┐
                    │   wto init      │
                    └────────┬────────┘
                             │
        ┌────────────────────┼────────────────────┐
        │                    │                    │
┌───────▼───────┐   ┌────────▼────────┐   ┌──────▼───────┐
│  .worktrees/  │   │   .worktrees/   │   │    main      │
│    auth/      │   │      api/       │   │  worktree    │
│               │   │                 │   │              │
│ branch:       │   │ branch:         │   │ branch:      │
│ feature/auth  │   │ feature/api     │   │ feature/x    │
└───────┬───────┘   └────────┬────────┘   └──────┬───────┘
        │                    │                    │
        │    parallel work   │                    │
        │                    │                    │
        └────────────────────┼────────────────────┘
                             │
                    ┌────────▼────────┐
                    │   wto merge     │
                    └────────┬────────┘
                             │
                    ┌────────▼────────┐
                    │   integration   │
                    │     branch      │
                    └─────────────────┘
```

### Execution Stages

1. **init** - Configuration loaded, worktrees created
2. **parallel** - Multiple phases running concurrently
3. **merge** - Combining parallel branches
4. **serial** - Sequential phases (dependencies)
5. **cleanup** - Removing worktrees
6. **complete** - All done

## Integration with Claude Code

Generate prompts for AI agents:

```bash
wto prompt auth
```

This outputs a markdown prompt with:
- Phase description and checkpoints
- Owned file patterns
- Conflict zones to avoid
- Relevant context files
- Available commands

## Examples

See the `examples/` directory:

- `sveltekit-supabase/` - SvelteKit with Supabase
- `nextjs-prisma/` - Next.js with Prisma
- `python-fastapi/` - Python FastAPI project

## License

MIT
