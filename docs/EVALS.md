# Evals

The eval harness answers one question with numbers: on your tasks, does the orchestrated workflow do better than a single session, and at what cost? Use it before adopting the full loop for a kind of work, and again after changing the skill, an agent file or a model.

It needs Python 3.9 or newer and nothing else. The shipped arms call the `claude` CLI; any command that reads a prompt on stdin and edits files in its working directory can be an arm.

## How it works

For every task, arm and trial the runner:

1. copies the task's `fixture/` directory into a fresh temporary workspace
2. starts the arm's command in that workspace and sends it the task prompt on stdin
3. copies the task's `checks/` directory, if it has one, over the workspace, so the files used for checking are the task's own and not whatever the agent left
4. runs the task's proving command in the workspace; exit code 0 is a pass
5. appends one JSON line with the outcome, duration and (when the agent reports it) cost

The proving command decides the result. Nothing the agent says about its own work is counted.

## Run it

```bash
python evals/run.py run --tasks evals/tasks --arms evals/arms.json --trials 3
```

Useful flags: `--task ID` and `--arm NAME` (repeatable) to narrow the run, `--out DIR` and `--run-id ID` to choose where results go, `--keep` to leave the workspaces in place for inspection.

Results are written to `evals/results/<run-id>.jsonl`. To print the summary again later:

```bash
python evals/run.py summarize evals/results/<run-id>.jsonl
```

The summary shows, per arm, the number of trials, passes, pass rate, median duration and mean cost, and the pass count per task.

## Write a task

A task is a directory under `evals/tasks/`:

```
evals/tasks/my-task/
  task.json
  fixture/          starting workspace, copied for each trial
  checks/           optional; copied over the workspace after the agent finishes, before the proving command runs
```

`task.json`:

```json
{
  "id": "my-task",
  "prompt": "The export command drops the last row. Find the cause and fix it.",
  "prove": "python -m unittest -q",
  "timeout_s": 1800,
  "prove_timeout_s": 300
}
```

Guidelines:

- Take tasks from work you have actually done: a bug you fixed, a feature that spanned several files, a retired CTF challenge. Reset the fixture to the state before the fix.
- The proving command must fail on the untouched fixture, and the agent must not be able to pass it by editing the test. Put the tests the proving command runs in `checks/`: they are overlaid after the agent exits, so a rewritten or deleted test is replaced by the real one. The agent never sees files that exist only in `checks/`, so the prompt has to describe the expected behaviour.
- Write the prompt the way you would really ask. Do not describe the solution.
- Include both kinds of task: ones a single session should handle, and ones large enough that you expect orchestration to help. The interesting result is where the line falls.

`evals/tasks/example-fix-off-by-one` is a minimal working example.

## Arms

`evals/arms.json` lists the setups to compare:

```json
[
  { "name": "solo",    "argv": ["claude", "-p", "--output-format", "json"], "prompt_prefix": "" },
  { "name": "orchaex", "argv": ["claude", "-p", "--output-format", "json"], "prompt_prefix": "/orchestrator-executor " }
]
```

The `orchaex` arm starts the skill by putting its slash command at the front of the prompt. If your Claude Code version does not expand slash commands in non-interactive mode, replace the prefix with a plain instruction such as `Use the orchestrator-executor skill for this task. `.

Add arms to compare models, harness levels (put the level in the prefix, for example `/orchestrator-executor level: lite. `) or a changed version of the skill. Headless runs need permission settings that let the agent edit files and run the project's tests in the workspace; configure those in your Claude Code settings before a long run.

## Reading the results

- Run at least 3 trials per task and arm. Agent runs vary, and one trial tells you little.
- Compare pass rate first, then cost and duration. An arm that passes slightly more often at many times the cost is rarely worth it for that kind of task.
- A handful of tasks shows direction, not proof. Treat small differences as noise.
- When an arm fails, rerun that task with `--keep` and read the workspace. The failure usually points at something to fix in a brief, a proving command or the gate, and that fix becomes the next thing to measure.
