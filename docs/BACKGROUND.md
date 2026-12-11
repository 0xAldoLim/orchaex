# Unattended and parallel runs

The loop does not need someone watching it. With a ledger for state and proving commands for truth, a run can go on in the background while you review results as changes, not as a conversation.

## One run, one worktree

Give every unattended run its own git worktree and branch so runs cannot overwrite each other and your own checkout stays clean:

```bash
git worktree add ../myrepo-csv-export -b feat/csv-export
cd ../myrepo-csv-export
```

Rules that keep parallel runs safe:

- One writer per worktree. Two runs never share a working directory.
- Split work between runs by files, not by topic. If two runs need the same file, sequence them.
- Each run keeps its own ledger under `.orchestrator/<run-name>/` in its worktree.

## Starting a run without a terminal session

Claude Code runs a single prompt non-interactively with `-p`:

```bash
claude -p "/orchestrator-executor Implement the plan in docs/plans/csv-export.md"
```

For a run that should follow fixed steps, use the workflow script described in [WORKFLOW.md](WORKFLOW.md).

Before leaving a run alone:

- Set permissions so the agent can edit files and run the project's tests in that worktree, and nothing more. Do not grant push, deploy or access to credentials to an unattended run.
- Make sure the plan names a proving command for every task. An unattended run with no way to check itself produces confident guesses.
- State the stop conditions in the prompt or plan. The skill's defaults apply: no destructive operations, nothing outside the authorized scope, no push, merge, publish or deploy.

## Reviewing the result

Review an unattended run the way you would review a colleague's branch:

1. Read the ledger's Current state, Rulings, Parked findings and Claimed vs verified sections.
2. Read the diff against the start commit.
3. Rerun the proving commands yourself.
4. Open a pull request from the branch if it holds up. Merging stays a human decision.

If a run stopped part way, start a new session in the same worktree and tell it to resume from the ledger. It rereads the ledger, reconciles it with the actual state of the files and continues from the first unfinished task.

## Scheduled and triggered runs

The same pattern works on a schedule or from CI: a nightly run that works through a list of small fixes, or a run started when an issue is labelled. Keep these narrow. A scheduled run should have a fixed scope, a proving command, a branch of its own and a pull request as its only output.

Security work is the exception: do not run active testing unattended. Scope has to be confirmed by a person before any active step, and that confirmation does not carry over to a later run.
