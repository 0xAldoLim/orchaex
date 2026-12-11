# Context

What each agent sees decides how well it works. More agents do not fix a bad context; a smaller, sharper one usually does. These rules apply to the orchestrator's own context and to every brief.

## The orchestrator's context
- Keep conclusions, drop raw material. Long file reads, logs and tool output belong in a subagent or a file; what comes back to you is the finding and a path.
- The ledger is your memory, not the conversation. Anything you would need after a context compaction goes in the ledger when you learn it, not later.
- Rewrite the ledger's Current state block as the run moves. On resume, read the ledger before anything else.
- If your context is more than about half full and the run is not nearly done, write the state down and continue from the ledger rather than pushing on.

## Research before plan
Understanding is the cheapest place to catch an error: a wrong line in a research note becomes several wrong plan steps and hundreds of wrong lines of code. Spend your own review effort in this order: research note, plan, then code. How to produce the note is in `coding-playbook.md`.

## Briefs
- Self-contained: the subagent knows nothing you do not tell it. State the goal, where the task fits, the writable scope, the frozen acceptance criteria and the proving command.
- By reference: pass file paths, commit ranges and report paths. Do not paste file contents, earlier transcripts or accumulated history.
- Only what this task needs. Decisions from other tasks go in as one-line rulings, not as the discussion that produced them.
- Constraints over advice, numbers over adjectives: "at most 3 files", "25 tool actions", "no new dependencies".
- Say what has already failed, so it is not tried again.

## What comes back
- A short structured final message (status, changed files, test line, deviations, deferred, concerns) and a report file for the detail.
- Summaries are claims. Evidence is the diff and the output of a command.
- Long tool output is summarized with the exact lines that matter and the raw output saved to a file. Do not truncate blindly.

## Project knowledge
- Keep a short map file at the repo root (`CLAUDE.md` or `AGENTS.md`): what the project is, how to build and test it, the rules that are easy to break, and pointers to deeper docs. Agents load it every session, so every line costs tokens on every run; move detail into linked files that are read only when needed.
- Put procedures that apply only sometimes into skills or reference files loaded on demand, not into the always-loaded file.
