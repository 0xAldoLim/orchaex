"""Fake agent: fixes the example task and reports cost as JSON on stdout."""
import json
import sys

sys.stdin.read()
with open("ranges.py", "w", encoding="utf-8") as fh:
    fh.write(
        "def inclusive_sum(start, end):\n"
        "    total = 0\n"
        "    for value in range(start, end + 1):\n"
        "        total += value\n"
        "    return total\n"
    )
print(json.dumps({"type": "result", "total_cost_usd": 0.25, "num_turns": 3}))
