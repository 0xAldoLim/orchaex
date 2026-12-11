"""Fake agent: changes nothing in its workspace and prints plain text.

If a file path is given as the first argument, writes the prompt received on
stdin and the working directory to it as JSON.
"""
import json
import os
import sys

prompt = sys.stdin.read()
if len(sys.argv) > 1:
    with open(sys.argv[1], "w", encoding="utf-8") as fh:
        json.dump({"prompt": prompt, "cwd": os.getcwd()}, fh)
print("did nothing")
