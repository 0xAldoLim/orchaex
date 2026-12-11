#!/usr/bin/env python3
"""Eval harness: run coding tasks against one or more agent setups ("arms").

Each trial copies a task fixture into a fresh temporary workspace, runs the
arm's command there with the task prompt on stdin, copies the task's optional
checks/ files over the workspace, then runs the task's prove command in the
same workspace. Exit code 0 from prove means a pass.

Usage:
    python evals/run.py run --tasks evals/tasks --arms evals/arms.json --trials 3
    python evals/run.py summarize evals/results/<run-id>.jsonl

Standard library only; Python 3.9+.
"""

import argparse
import datetime
import json
import math
import os
import shutil
import signal
import stat
import statistics
import subprocess
import sys
import tempfile
import time

DEFAULT_TIMEOUT_S = 1800
DEFAULT_PROVE_TIMEOUT_S = 300
EXIT_OK = 0
EXIT_BAD_INPUT = 2
_KILL_GRACE_S = 10


class BadInput(Exception):
    """Raised for invalid tasks, arms or selections (exit code 2)."""


# ---------------------------------------------------------------------------
# Loading and validation
# ---------------------------------------------------------------------------

def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        raise BadInput("file not found: %s" % path)
    except (OSError, UnicodeDecodeError) as exc:
        raise BadInput("cannot read %s: %s" % (path, exc))
    except json.JSONDecodeError as exc:
        raise BadInput("malformed JSON in %s: %s" % (path, exc))


def _positive_number(value, field, where):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise BadInput("%s: '%s' must be a positive number" % (where, field))
    return value


def load_tasks(tasks_dir):
    """Return a list of task dicts sorted by id. Raises BadInput."""
    if not os.path.isdir(tasks_dir):
        raise BadInput("tasks directory not found: %s" % tasks_dir)
    tasks = []
    seen = set()
    for entry in sorted(os.listdir(tasks_dir)):
        task_dir = os.path.join(tasks_dir, entry)
        if entry.startswith(".") or not os.path.isdir(task_dir):
            continue
        task_json = os.path.join(task_dir, "task.json")
        data = _read_json(task_json)
        if not isinstance(data, dict):
            raise BadInput("%s: expected a JSON object" % task_json)
        for field in ("id", "prompt", "prove"):
            if not isinstance(data.get(field), str) or not data[field].strip():
                raise BadInput("%s: '%s' must be a non-empty string" % (task_json, field))
        timeout_s = _positive_number(
            data.get("timeout_s", DEFAULT_TIMEOUT_S), "timeout_s", task_json)
        prove_timeout_s = _positive_number(
            data.get("prove_timeout_s", DEFAULT_PROVE_TIMEOUT_S), "prove_timeout_s", task_json)
        fixture = os.path.join(task_dir, "fixture")
        if not os.path.isdir(fixture):
            raise BadInput("%s: missing fixture/ directory" % task_dir)
        # Optional files copied over the workspace after the agent and before
        # prove, so the agent cannot pass by editing the checks themselves.
        checks = os.path.join(task_dir, "checks")
        if data["id"] in seen:
            raise BadInput("duplicate task id: %s" % data["id"])
        seen.add(data["id"])
        tasks.append({
            "id": data["id"],
            "prompt": data["prompt"],
            "prove": data["prove"],
            "timeout_s": timeout_s,
            "prove_timeout_s": prove_timeout_s,
            "fixture": fixture,
            "checks": checks if os.path.isdir(checks) else None,
        })
    if not tasks:
        raise BadInput("no tasks found in %s" % tasks_dir)
    return tasks


def load_arms(arms_path):
    """Return a list of arm dicts. Raises BadInput."""
    data = _read_json(arms_path)
    if not isinstance(data, list) or not data:
        raise BadInput("%s: expected a non-empty JSON list of arms" % arms_path)
    arms = []
    seen = set()
    for i, arm in enumerate(data):
        where = "%s: arm #%d" % (arms_path, i)
        if not isinstance(arm, dict):
            raise BadInput("%s: expected a JSON object" % where)
        name = arm.get("name")
        if not isinstance(name, str) or not name.strip():
            raise BadInput("%s: 'name' must be a non-empty string" % where)
        argv = arm.get("argv")
        if (not isinstance(argv, list) or not argv
                or not all(isinstance(a, str) for a in argv) or not argv[0]):
            raise BadInput("%s: 'argv' must be a non-empty list of strings" % where)
        prefix = arm.get("prompt_prefix", "")
        if not isinstance(prefix, str):
            raise BadInput("%s: 'prompt_prefix' must be a string" % where)
        if name in seen:
            raise BadInput("duplicate arm name: %s" % name)
        seen.add(name)
        arms.append({"name": name, "argv": list(argv), "prompt_prefix": prefix})
    return arms


def _select(items, wanted, key, kind):
    if not wanted:
        return items
    known = {item[key]: item for item in items}
    unknown = [w for w in wanted if w not in known]
    if unknown:
        raise BadInput("unknown %s: %s (known: %s)" % (
            kind, ", ".join(unknown), ", ".join(sorted(known))))
    chosen = []
    for w in wanted:
        if known[w] not in chosen:
            chosen.append(known[w])
    return chosen


# ---------------------------------------------------------------------------
# Process handling
# ---------------------------------------------------------------------------

class _ProcessGroup:
    """Tracks a started process and everything it spawns so it can all be killed.

    POSIX: the process leads a new session; the whole process group is killed.
    Windows: the process is put in a Job Object (kill-on-close), so children are
    killed even after the parent has exited. Falls back to taskkill /T.
    """

    def __init__(self, proc):
        self.proc = proc
        self._job = None
        if os.name == "nt":
            self._job = _win_job_for(proc.pid)

    def kill_all(self):
        if os.name == "nt":
            if self._job is not None:
                _WIN.TerminateJobObject(self._job, 1)
                _WIN.CloseHandle(self._job)
                self._job = None
            elif self.proc.poll() is None:
                try:
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   timeout=_KILL_GRACE_S)
                except (OSError, subprocess.SubprocessError):
                    pass
        else:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except OSError:
                pass
        if self.proc.poll() is None:
            try:
                self.proc.kill()
            except OSError:
                pass


_WIN = None
if os.name == "nt":
    try:
        import ctypes
        from ctypes import wintypes

        class _IoCounters(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in (
                "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

        class _BasicLimit(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class _ExtendedLimit(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", _BasicLimit),
                ("IoInfo", _IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        _WIN = ctypes.WinDLL("kernel32", use_last_error=True)
        _WIN.CreateJobObjectW.restype = wintypes.HANDLE
        _WIN.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        _WIN.SetInformationJobObject.restype = wintypes.BOOL
        _WIN.SetInformationJobObject.argtypes = [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        _WIN.OpenProcess.restype = wintypes.HANDLE
        _WIN.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        _WIN.AssignProcessToJobObject.restype = wintypes.BOOL
        _WIN.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        _WIN.TerminateJobObject.restype = wintypes.BOOL
        _WIN.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        _WIN.CloseHandle.restype = wintypes.BOOL
        _WIN.CloseHandle.argtypes = [wintypes.HANDLE]
        _WIN_EXT = _ExtendedLimit
    except (ImportError, OSError, AttributeError):
        _WIN = None

_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_PROCESS_SET_QUOTA = 0x0100
_PROCESS_TERMINATE = 0x0001


def _win_job_for(pid):
    """Create a kill-on-close Job Object holding pid. Returns a handle or None."""
    if _WIN is None:
        return None
    job = _WIN.CreateJobObjectW(None, None)
    if not job:
        return None
    info = _WIN_EXT()
    info.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    ok = _WIN.SetInformationJobObject(
        job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info))
    handle = _WIN.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, pid) if ok else None
    if handle:
        ok = _WIN.AssignProcessToJobObject(job, handle)
        _WIN.CloseHandle(handle)
    if not ok or not handle:
        _WIN.CloseHandle(job)
        return None
    return job


def _tail(text, limit=500):
    text = text.strip()
    return text if len(text) <= limit else "..." + text[-limit:]


def run_process(cmd, cwd, stdin_text, timeout_s, shell=False):
    """Run cmd and return (exit_code, stdout, stderr, timed_out, wall_seconds).

    Completion means the process itself exited (not that its output closed).
    Output goes to temporary files, so background children that keep the
    handles open cannot stall the runner. Anything the process started is
    killed once it has exited or timed out. Raises OSError if it cannot start.
    """
    kwargs = {}
    if os.name != "nt":
        kwargs["start_new_session"] = True
    with tempfile.TemporaryFile() as fin, tempfile.TemporaryFile() as fout, \
            tempfile.TemporaryFile() as ferr:
        if stdin_text is not None:
            fin.write(stdin_text.encode("utf-8"))
            fin.seek(0)
        start = time.monotonic()
        proc = subprocess.Popen(
            cmd, cwd=cwd, shell=shell,
            stdin=fin if stdin_text is not None else subprocess.DEVNULL,
            stdout=fout, stderr=ferr, **kwargs)
        group = _ProcessGroup(proc)
        timed_out = False
        try:
            proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
        wall = time.monotonic() - start
        group.kill_all()
        try:
            proc.wait(timeout=_KILL_GRACE_S)
        except subprocess.TimeoutExpired:
            pass
        fout.seek(0)
        ferr.seek(0)
        out = fout.read().decode("utf-8", errors="replace")
        err = ferr.read().decode("utf-8", errors="replace")
    return (None if timed_out else proc.returncode), out, err, timed_out, wall


def _resolve_argv(argv):
    """Resolve argv[0] to an absolute path (PATH lookup handles .exe/.cmd). None if missing."""
    exe = argv[0]
    if os.path.dirname(exe):
        exe = os.path.abspath(exe)
        return [exe] + list(argv[1:]) if os.path.isfile(exe) else None
    found = shutil.which(exe)
    if found is None:
        return None
    return [os.path.abspath(found)] + list(argv[1:])


def _finite_number(value):
    return (not isinstance(value, bool) and isinstance(value, (int, float))
            and math.isfinite(value))


def parse_agent_stdout(stdout):
    """Return (cost_usd, num_turns) from a JSON object on stdout, else (None, None)."""
    try:
        data = json.loads(stdout.strip())
    except ValueError:
        return None, None
    if not isinstance(data, dict):
        return None, None
    cost = data.get("total_cost_usd")
    turns = data.get("num_turns")
    if not _finite_number(cost):
        cost = None
    if isinstance(turns, bool) or not isinstance(turns, int) or turns < 0:
        turns = None
    return cost, turns


def _make_writable_and_remove(path):
    """Delete path; retry briefly (files may still be closing), then give up quietly."""
    for attempt in range(5):
        for root, dirs, files in os.walk(path):
            for name in dirs + files:
                try:
                    os.chmod(os.path.join(root, name), stat.S_IRWXU)
                except OSError:
                    pass
        shutil.rmtree(path, ignore_errors=True)
        if not os.path.exists(path):
            return
        time.sleep(0.2 * (attempt + 1))


# ---------------------------------------------------------------------------
# Trials
# ---------------------------------------------------------------------------

def _clear_path(path):
    """Remove whatever is at path (file, link or directory) so a file can go there."""
    if os.path.isdir(path) and not os.path.islink(path):
        _make_writable_and_remove(path)
    elif os.path.lexists(path):
        try:
            os.chmod(path, stat.S_IRWXU)
        except OSError:
            pass
        os.remove(path)


def overlay_checks(checks_dir, workspace):
    """Copy every file under checks_dir into workspace at the same relative path,
    replacing anything already there. checks_dir itself is only read."""
    for root, _dirs, files in os.walk(checks_dir):
        rel = os.path.relpath(root, checks_dir)
        dest_dir = workspace if rel == os.curdir else os.path.join(workspace, rel)
        if os.path.lexists(dest_dir) and (os.path.islink(dest_dir)
                                          or not os.path.isdir(dest_dir)):
            _clear_path(dest_dir)
        os.makedirs(dest_dir, exist_ok=True)
        for name in files:
            dest = os.path.join(dest_dir, name)
            _clear_path(dest)
            shutil.copy2(os.path.join(root, name), dest)


def run_trial(task, arm, trial, keep=False):
    """Run one trial and return its result record. Never raises for agent problems."""
    record = {
        "task": task["id"],
        "arm": arm["name"],
        "trial": trial,
        "passed": False,
        "agent_exit": None,
        "agent_timed_out": False,
        "prove_exit": None,
        "duration_s": None,
        "cost_usd": None,
        "num_turns": None,
        "error": None,
    }
    errors = []
    tmp_root = tempfile.mkdtemp(prefix="orchaex-eval-")
    workspace = os.path.join(tmp_root, "work")
    try:
        shutil.copytree(task["fixture"], workspace)

        argv = _resolve_argv(arm["argv"])
        if argv is None:
            errors.append("agent not found: %s" % arm["argv"][0])
        else:
            try:
                code, stdout, stderr, timed_out, wall = run_process(
                    argv, workspace, arm["prompt_prefix"] + task["prompt"],
                    task["timeout_s"])
                record["agent_exit"] = code
                record["agent_timed_out"] = timed_out
                record["duration_s"] = round(wall, 3)
                record["cost_usd"], record["num_turns"] = parse_agent_stdout(stdout)
                problem = None
                if timed_out:
                    problem = "agent timed out after %ss" % task["timeout_s"]
                elif code != 0:
                    problem = "agent exited with code %d" % code
                if problem:
                    if stderr.strip():
                        problem += "; stderr: %s" % _tail(stderr)
                    errors.append(problem)
            except OSError as exc:
                errors.append("agent failed to start: %s" % exc)

        if task.get("checks"):
            try:
                overlay_checks(task["checks"], workspace)
            except OSError as exc:
                errors.append("checks overlay failed: %s" % exc)

        try:
            p_code, _out, _err, p_timed_out, _wall = run_process(
                task["prove"], workspace, None, task["prove_timeout_s"], shell=True)
            record["prove_exit"] = p_code
            if p_timed_out:
                errors.append("prove timed out after %ss" % task["prove_timeout_s"])
        except OSError as exc:
            errors.append("prove failed to start: %s" % exc)
    except Exception as exc:  # keep the run going on unexpected harness errors
        errors.append("harness error: %s: %s" % (type(exc).__name__, exc))
    finally:
        if keep:
            print("  kept workspace: %s" % workspace)
        else:
            _make_writable_and_remove(tmp_root)

    record["error"] = "; ".join(errors) if errors else None
    record["passed"] = record["prove_exit"] == 0 and record["error"] is None
    return record


def default_run_id():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

def summarize_records(records):
    """Return {"arms": {name: stats}, "tasks": {task: {arm: (passes, trials)}}}."""
    arms = {}
    tasks = {}
    for rec in records:
        a = arms.setdefault(rec["arm"], {"trials": 0, "passes": 0, "durations": [], "costs": []})
        a["trials"] += 1
        if rec.get("passed"):
            a["passes"] += 1
        if _finite_number(rec.get("duration_s")):
            a["durations"].append(rec["duration_s"])
        if _finite_number(rec.get("cost_usd")):
            a["costs"].append(rec["cost_usd"])
        t = tasks.setdefault(rec["task"], {})
        passes, trials = t.get(rec["arm"], (0, 0))
        t[rec["arm"]] = (passes + (1 if rec.get("passed") else 0), trials + 1)
    stats = {}
    for name, a in arms.items():
        stats[name] = {
            "trials": a["trials"],
            "passes": a["passes"],
            "pass_rate": a["passes"] / a["trials"] if a["trials"] else 0.0,
            "median_duration_s": statistics.median(a["durations"]) if a["durations"] else None,
            "mean_cost_usd": statistics.mean(a["costs"]) if a["costs"] else None,
        }
    return {"arms": stats, "tasks": tasks}


def _table(header, rows):
    widths = [len(h) for h in header]
    for row in rows:
        widths = [max(w, len(c)) for w, c in zip(widths, row)]
    lines = ["  ".join(c.ljust(w) for c, w in zip(header, widths)).rstrip()]
    lines.append("  ".join("-" * w for w in widths))
    for row in rows:
        lines.append("  ".join(c.ljust(w) for c, w in zip(row, widths)).rstrip())
    return "\n".join(lines)


def format_summary(summary):
    arm_names = sorted(summary["arms"])
    rows = []
    for name in arm_names:
        s = summary["arms"][name]
        rows.append([
            name,
            str(s["trials"]),
            str(s["passes"]),
            "%.1f%%" % (100.0 * s["pass_rate"]),
            "n/a" if s["median_duration_s"] is None else "%.1f" % s["median_duration_s"],
            "n/a" if s["mean_cost_usd"] is None else "%.4f" % s["mean_cost_usd"],
        ])
    out = ["Per arm",
           _table(["arm", "trials", "passes", "pass_rate", "median_s", "mean_cost_usd"], rows)]
    task_rows = []
    for task in sorted(summary["tasks"]):
        row = [task]
        for name in arm_names:
            cell = summary["tasks"][task].get(name)
            row.append("-" if cell is None else "%d/%d" % cell)
        task_rows.append(row)
    out.append("")
    out.append("Per task (passes/trials)")
    out.append(_table(["task"] + arm_names, task_rows))
    return "\n".join(out)


def read_records(path):
    if not os.path.isfile(path):
        raise BadInput("results file not found: %s" % path)
    records = []
    with open(path, "r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError as exc:
                raise BadInput("%s:%d: malformed JSON: %s" % (path, lineno, exc))
            if not isinstance(rec, dict) or "arm" not in rec or "task" not in rec:
                raise BadInput("%s:%d: not a trial record" % (path, lineno))
            records.append(rec)
    return records


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _flatten(values):
    if not values:
        return []
    return [v for group in values for v in group]


def cmd_run(args):
    if args.trials < 1:
        raise BadInput("--trials must be at least 1")
    tasks = _select(load_tasks(args.tasks), _flatten(args.task), "id", "task")
    arms = _select(load_arms(args.arms), _flatten(args.arm), "name", "arm")
    run_id = args.run_id or default_run_id()
    if not run_id.strip() or os.path.basename(run_id) != run_id:
        raise BadInput("--run-id must be a plain file name: %r" % run_id)
    os.makedirs(args.out, exist_ok=True)
    out_path = os.path.join(args.out, run_id + ".jsonl")

    records = []
    for task in tasks:
        for arm in arms:
            for trial in range(1, args.trials + 1):
                print("[%s] %s trial %d ..." % (arm["name"], task["id"], trial), flush=True)
                rec = run_trial(task, arm, trial, keep=args.keep)
                with open(out_path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec) + "\n")
                records.append(rec)
                status = "PASS" if rec["passed"] else "FAIL"
                detail = " (%s)" % rec["error"] if rec["error"] else ""
                took = "n/a" if rec["duration_s"] is None else "%.1fs" % rec["duration_s"]
                print("  %s in %s%s" % (status, took, detail), flush=True)
    print("")
    print("Results: %s" % out_path)
    print(format_summary(summarize_records(records)))
    return EXIT_OK


def cmd_summarize(args):
    records = read_records(args.file)
    if not records:
        raise BadInput("no trial records in %s" % args.file)
    print(format_summary(summarize_records(records)))
    return EXIT_OK


def build_parser():
    here = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser(description="Run and summarize agent coding evals.")
    sub = parser.add_subparsers(dest="command")
    sub.required = True

    run_p = sub.add_parser("run", help="run tasks x arms x trials")
    run_p.add_argument("--tasks", default=os.path.join(here, "tasks"),
                       help="directory of task folders")
    run_p.add_argument("--arms", default=os.path.join(here, "arms.json"),
                       help="JSON list of arms")
    run_p.add_argument("--trials", type=int, default=1, help="trials per task and arm")
    run_p.add_argument("--task", nargs="+", action="append", metavar="ID",
                       help="only run these task ids")
    run_p.add_argument("--arm", nargs="+", action="append", metavar="NAME",
                       help="only run these arms")
    run_p.add_argument("--out", default=os.path.join(here, "results"),
                       help="directory for result files")
    run_p.add_argument("--run-id", default=None, help="result file name (default: UTC timestamp)")
    run_p.add_argument("--keep", action="store_true", help="keep trial workspaces")
    run_p.set_defaults(func=cmd_run)

    sum_p = sub.add_parser("summarize", help="print a summary of a results file")
    sum_p.add_argument("file", help="results .jsonl file")
    sum_p.set_defaults(func=cmd_summarize)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except BadInput as exc:
        print("error: %s" % exc, file=sys.stderr)
        return EXIT_BAD_INPUT


if __name__ == "__main__":
    sys.exit(main())
