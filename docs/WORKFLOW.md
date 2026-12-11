# The loop as a workflow script

`workflows/orchaex-run.js` runs the orchaex loop as code. The order of steps, the review rounds and the stopping rules are fixed in the script; agents are called only for the work inside each step. Use it when the plan is already written and you want the same procedure every time, for example on unattended or repeated runs.

The skill remains the way to work when the plan is still taking shape, because there the orchestrator has to make judgment calls between steps.

## What the script does

1. **Plan check.** A reviewer checks the plan for coverage, conflicts and proving commands that cannot fail. If it asks for a revision the script stops and returns the defects. At `lite` this step is skipped, so check the plan yourself before starting.
2. **Execute.** Tasks run in order, one executor each. If a task comes back blocked or needing context, later tasks do not run.
3. **Review.** Depending on the level: after every task (`full`), once over all tasks (`standard`), or not at all (`lite`).
4. **Validate.** Each Critical or Important finding is checked by its own reviewer. Unconfirmed findings are dropped and listed. If a validator returns nothing twice, the finding is parked, not dropped.
5. **Fix loop.** Confirmed findings go back to an executor, followed by a scoped re-review. Rounds 1 to 3 use `opus`, rounds 4 and 5 use `fable`, and anything left after round 5 is returned as parked. A fix that comes back blocked ends the loop and parks its findings.
6. **Verify.** A reviewer starts from the assumption that the goal was not met and checks each goal truth. It runs on `fable` at `full` and on `opus` otherwise.

The script does not replace your own check. When it returns, read the diff and rerun the proving commands yourself before relying on the result.

## Install

The script needs the `executor` and `reviewer` agents from this repo installed (see the README). Copy the script into a project's workflow folder:

```bash
mkdir -p .claude/workflows
cp path/to/orchaex/workflows/orchaex-run.js .claude/workflows/
```

## Run

Ask Claude Code to run the `orchaex-run` workflow and give it the plan. The script takes one input object:

```json
{
  "goal": "Add CSV export to the reports page",
  "goalTruths": [
    "A user can download a report as CSV from the reports page",
    "The CSV contains every row the on-screen table shows"
  ],
  "level": "standard",
  "howToRun": "npm run dev, then open /reports",
  "tasks": [
    {
      "id": "T1",
      "title": "Add CSV serializer",
      "scope": "src/reports/csv.ts, src/reports/csv.test.ts",
      "accept": ["serializes all columns", "escapes commas, quotes and newlines"],
      "prove": "npm test -- csv"
    }
  ]
}
```

`level` is `lite`, `standard` (default) or `full`; the levels are described in the skill. Two optional fields are also accepted: `startRef`, the commit the change is compared against, and `constraints` on a task. The script returns one object with the plan-check result, the status of every task, dropped, parked and minor findings, the verification result and an overall `ok` flag. `ok` is true only when every task finished, nothing is parked and every goal truth holds.

Workflows start many agents and use a correspondingly large number of tokens. Start with a small plan.

## Testing the script

`workflows/tests/` contains a harness that runs the script against a mocked workflow API and checks the control flow: early exits, the fix-loop bound, model escalation and the final `ok` flag. It needs a JavaScript runtime:

```bash
node workflows/tests/mock_run.js
```
