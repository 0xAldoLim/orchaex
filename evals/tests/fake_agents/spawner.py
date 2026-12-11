"""Fake agent: fixes the example task, leaves a long-running child holding its
stdout/stderr (like a dev server), reports cost as JSON and exits 0.

If a file path is given as the first argument, writes the working directory to it.
"""
import json
import os
import subprocess
import sys

sys.stdin.read()
if len(sys.argv) > 1:
    with open(sys.argv[1], "w", encoding="utf-8") as fh:
        json.dump({"cwd": os.getcwd()}, fh)
with open("ranges.py", "w", encoding="utf-8") as fh:
    fh.write(
        "def inclusive_sum(start, end):\n"
        "    return sum(range(start, end + 1))\n"
    )
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
print(json.dumps({"total_cost_usd": 0.5, "num_turns": 7}), flush=True)
