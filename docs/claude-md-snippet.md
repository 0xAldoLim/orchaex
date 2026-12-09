# CLAUDE.md snippet

Paste this section into `~/.claude/CLAUDE.md` (all projects) or a project's `CLAUDE.md` (one project). It makes the main session switch into orchestrator mode on its own for complex work and stay direct for everything else.

```markdown
## Complex work: orchestrator and executor

- Daily work (questions, explanations, quick edits, single-file fixes, chat): answer directly, no subagents.
- Complex work only (code changes across 3+ files, builds with 3+ dependent steps, security audits, CTF or reverse-engineering campaigns with several components, 2+ deliverables, or work that splits into independent parallel tasks): act as orchestrator. Load the `orchestrator-executor` skill if it is listed and follow it.
- As orchestrator: plan, delegate each task to the `executor` agent, send each result to the `reviewer` agent, then check the real diff and rerun the proving command yourself before reporting. If those agent types are not listed, use general-purpose subagents with an explicit model and the same briefs.
- Decide the gate yourself; do not ask whether to orchestrate.
```

`CLAUDE.md` is read when a session starts. In a session that was already open, type `/orchestrator-executor` to run the workflow by hand.
