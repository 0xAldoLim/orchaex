import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
EVALS_DIR = os.path.dirname(TESTS_DIR)
sys.path.insert(0, EVALS_DIR)

import run  # noqa: E402

FAKES = os.path.join(TESTS_DIR, "fake_agents")
EXAMPLE_TASK = os.path.join(EVALS_DIR, "tasks", "example-fix-off-by-one")
RUN_PY = os.path.join(EVALS_DIR, "run.py")


def fake(name, *extra):
    return [sys.executable, os.path.join(FAKES, name + ".py")] + list(extra)


class HarnessTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="orchaex-eval-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.tasks_dir = os.path.join(self.tmp, "tasks")
        self.out_dir = os.path.join(self.tmp, "results")
        os.makedirs(self.tasks_dir)
        self.add_task("example-fix-off-by-one")

    def add_task(self, task_id, **overrides):
        dest = os.path.join(self.tasks_dir, task_id)
        shutil.copytree(EXAMPLE_TASK, dest,
                        ignore=shutil.ignore_patterns("__pycache__"))
        with open(os.path.join(dest, "task.json"), encoding="utf-8") as fh:
            data = json.load(fh)
        data["id"] = task_id
        data.update(overrides)
        with open(os.path.join(dest, "task.json"), "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        return dest

    def write_arms(self, arms):
        path = os.path.join(self.tmp, "arms.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(arms, fh)
        return path

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def run_eval(self, arms, *extra, run_id="t"):
        arms_path = self.write_arms(arms)
        code, out, err = self.run_cli(
            "run", "--tasks", self.tasks_dir, "--arms", arms_path,
            "--out", self.out_dir, "--run-id", run_id, *extra)
        return code, out, err, self.read_results(run_id)

    def read_results(self, run_id="t"):
        path = os.path.join(self.out_dir, run_id + ".jsonl")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]


class ShippedFilesTest(unittest.TestCase):
    def test_shipped_arms(self):
        arms = run.load_arms(os.path.join(EVALS_DIR, "arms.json"))
        by_name = {a["name"]: a for a in arms}
        argv = ["claude", "-p", "--output-format", "json"]
        self.assertEqual(by_name["solo"], {"name": "solo", "argv": argv, "prompt_prefix": ""})
        self.assertEqual(by_name["orchaex"], {
            "name": "orchaex", "argv": argv, "prompt_prefix": "/orchestrator-executor "})

    def test_example_task_loads_and_fixture_fails_as_shipped(self):
        tasks = run.load_tasks(os.path.join(EVALS_DIR, "tasks"))
        task = [t for t in tasks if t["id"] == "example-fix-off-by-one"][0]
        self.assertEqual(task["prove"], "python -m unittest -q")
        self.assertEqual(os.listdir(task["fixture"]), ["ranges.py"])
        self.assertEqual(os.listdir(task["checks"]), ["test_ranges.py"])
        work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, work, True)
        shutil.copytree(task["fixture"], os.path.join(work, "w"))
        run.overlay_checks(task["checks"], os.path.join(work, "w"))
        result = subprocess.run([sys.executable, "-m", "unittest", "-q"],
                                cwd=os.path.join(work, "w"),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertNotEqual(result.returncode, 0)

    def test_gitignore_ignores_results(self):
        with open(os.path.join(EVALS_DIR, ".gitignore"), encoding="utf-8") as fh:
            self.assertIn("results/", fh.read().split())


class TrialOutcomeTest(HarnessTestCase):
    def test_fixer_passes_and_cost_is_parsed(self):
        code, out, _err, recs = self.run_eval([{"name": "fix", "argv": fake("fixer")}])
        self.assertEqual(code, 0)
        self.assertEqual(len(recs), 1)
        rec = recs[0]
        self.assertTrue(rec["passed"])
        self.assertEqual(rec["agent_exit"], 0)
        self.assertFalse(rec["agent_timed_out"])
        self.assertEqual(rec["prove_exit"], 0)
        self.assertEqual(rec["cost_usd"], 0.25)
        self.assertEqual(rec["num_turns"], 3)
        self.assertIsNone(rec["error"])
        self.assertGreater(rec["duration_s"], 0)
        self.assertEqual((rec["task"], rec["arm"], rec["trial"]),
                         ("example-fix-off-by-one", "fix", 1))
        self.assertIn("Per arm", out)

    def test_noop_fails_by_prove_and_cost_is_null(self):
        code, _out, _err, recs = self.run_eval([{"name": "noop", "argv": fake("noop")}])
        self.assertEqual(code, 0)
        rec = recs[0]
        self.assertFalse(rec["passed"])
        self.assertEqual(rec["agent_exit"], 0)
        self.assertNotEqual(rec["prove_exit"], 0)
        self.assertIsNone(rec["cost_usd"])
        self.assertIsNone(rec["num_turns"])
        self.assertIsNone(rec["error"])

    def test_fixture_untouched(self):
        fixture = os.path.join(self.tasks_dir, "example-fix-off-by-one", "fixture")
        before = {}
        for name in os.listdir(fixture):
            with open(os.path.join(fixture, name), "rb") as fh:
                before[name] = fh.read()
        self.run_eval([{"name": "fix", "argv": fake("fixer")}])
        after = {}
        for name in os.listdir(fixture):
            with open(os.path.join(fixture, name), "rb") as fh:
                after[name] = fh.read()
        self.assertEqual(before, after)

    def test_prompt_prefix_on_stdin_and_cwd_is_temp_workspace(self):
        capture = os.path.join(self.tmp, "capture.json")
        self.run_eval([{"name": "n", "argv": fake("noop", capture), "prompt_prefix": "PFX "}])
        with open(capture, encoding="utf-8") as fh:
            seen = json.load(fh)
        with open(os.path.join(self.tasks_dir, "example-fix-off-by-one", "task.json"),
                  encoding="utf-8") as fh:
            prompt = json.load(fh)["prompt"]
        self.assertEqual(seen["prompt"], "PFX " + prompt)
        fixture = os.path.join(self.tasks_dir, "example-fix-off-by-one", "fixture")
        self.assertNotEqual(os.path.normcase(os.path.realpath(seen["cwd"])),
                            os.path.normcase(os.path.realpath(fixture)))
        self.assertEqual(os.path.basename(os.path.dirname(seen["cwd"]))[:13], "orchaex-eval-")
        # Workspace deleted after the trial without --keep.
        self.assertFalse(os.path.exists(seen["cwd"]))

    def test_keep_preserves_workspace(self):
        capture = os.path.join(self.tmp, "capture.json")
        self.run_eval([{"name": "n", "argv": fake("noop", capture)}], "--keep")
        with open(capture, encoding="utf-8") as fh:
            cwd = json.load(fh)["cwd"]
        self.addCleanup(shutil.rmtree, os.path.dirname(cwd), True)
        self.assertTrue(os.path.isfile(os.path.join(cwd, "ranges.py")))

    def test_timeout_recorded_not_raised(self):
        self.add_task("slow", timeout_s=1)
        start = time.monotonic()
        code, _out, _err, recs = self.run_eval(
            [{"name": "sleep", "argv": fake("sleeper")}], "--task", "slow")
        self.assertLess(time.monotonic() - start, 40)
        self.assertEqual(code, 0)
        rec = recs[0]
        self.assertFalse(rec["passed"])
        self.assertTrue(rec["agent_timed_out"])
        self.assertIsNone(rec["agent_exit"])
        self.assertIn("timed out", rec["error"])

    def test_missing_binary_recorded_not_raised(self):
        code, _out, _err, recs = self.run_eval(
            [{"name": "ghost", "argv": ["orchaex-no-such-agent-binary-xyz", "-p"]}])
        self.assertEqual(code, 0)
        rec = recs[0]
        self.assertFalse(rec["passed"])
        self.assertIsNone(rec["agent_exit"])
        self.assertFalse(rec["agent_timed_out"])
        self.assertIsNone(rec["duration_s"])
        self.assertIn("not found", rec["error"])

    def test_relative_agent_path_resolved_against_runner_cwd(self):
        self.assertIsNone(run._resolve_argv(["." + os.sep + "no-such-agent-xyz"]))
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        rel_exe = "." + os.sep + os.path.basename(sys.executable)
        old_cwd = os.getcwd()
        os.chdir(exe_dir)
        try:
            resolved = run._resolve_argv([rel_exe, "-V"])
            code, _out, _err, recs = self.run_eval(
                [{"name": "rel", "argv": [rel_exe] + fake("fixer")[1:]}])
        finally:
            os.chdir(old_cwd)
        self.assertTrue(os.path.isabs(resolved[0]))
        self.assertTrue(os.path.samefile(resolved[0], sys.executable))
        self.assertEqual(resolved[1:], ["-V"])
        self.assertEqual(code, 0)
        self.assertTrue(recs[0]["passed"], recs[0]["error"])

    def test_cost_must_be_finite_number(self):
        self.assertEqual(run.parse_agent_stdout('{"total_cost_usd": NaN, "num_turns": 2}'),
                         (None, 2))
        self.assertEqual(run.parse_agent_stdout('{"total_cost_usd": Infinity}'), (None, None))
        self.assertEqual(run.parse_agent_stdout('{"total_cost_usd": true, "num_turns": true}'),
                         (None, None))
        self.assertEqual(run.parse_agent_stdout('{"total_cost_usd": 1, "num_turns": 2.5}'),
                         (1, None))
        self.assertEqual(run.parse_agent_stdout('[1, 2]'), (None, None))

    def test_crashing_agent_recorded_as_failure(self):
        script = "import sys; sys.stderr.write('boom-details'); sys.exit(3)"
        arms = [{"name": "crash", "argv": [sys.executable, "-c", script]}]
        code, _out, _err, recs = self.run_eval(arms)
        self.assertEqual(code, 0)
        self.assertFalse(recs[0]["passed"])
        self.assertEqual(recs[0]["agent_exit"], 3)
        self.assertIn("code 3", recs[0]["error"])
        self.assertIn("boom-details", recs[0]["error"])

    def test_agent_leaving_background_child_finishes_promptly(self):
        self.add_task("bg", timeout_s=20)
        capture = os.path.join(self.tmp, "capture.json")
        start = time.monotonic()
        code, _out, _err, recs = self.run_eval(
            [{"name": "bg", "argv": fake("spawner", capture)}], "--task", "bg")
        self.assertLess(time.monotonic() - start, 15)
        self.assertEqual(code, 0)
        rec = recs[0]
        self.assertFalse(rec["agent_timed_out"])
        self.assertEqual(rec["agent_exit"], 0)
        self.assertEqual(rec["cost_usd"], 0.5)
        self.assertEqual(rec["num_turns"], 7)
        self.assertEqual(rec["prove_exit"], 0)
        self.assertTrue(rec["passed"])
        self.assertIsNone(rec["error"])
        self.assertLess(rec["duration_s"], 15)
        with open(capture, encoding="utf-8") as fh:
            cwd = json.load(fh)["cwd"]
        # The child was killed, so the workspace could be deleted.
        self.assertFalse(os.path.exists(cwd))

    def test_prove_timeout_recorded_and_run_continues(self):
        sleeper = '"%s" -c "import time; time.sleep(30)"' % sys.executable
        self.add_task("aaa-slow-prove", prove=sleeper, prove_timeout_s=1)
        start = time.monotonic()
        code, _out, _err, recs = self.run_eval([{"name": "noop", "argv": fake("noop")}])
        self.assertLess(time.monotonic() - start, 20)
        self.assertEqual(code, 0)
        self.assertEqual([r["task"] for r in recs],
                         ["aaa-slow-prove", "example-fix-off-by-one"])
        slow = recs[0]
        self.assertFalse(slow["passed"])
        self.assertIsNone(slow["prove_exit"])
        self.assertIn("prove timed out", slow["error"])
        self.assertEqual(recs[1]["prove_exit"], 1)

    def test_results_appended_to_same_run_file(self):
        self.run_eval([{"name": "noop", "argv": fake("noop")}])
        _c, _o, _e, recs = self.run_eval([{"name": "noop", "argv": fake("noop")}])
        self.assertEqual(len(recs), 2)


def _snapshot(directory):
    result = {}
    for root, _dirs, files in os.walk(directory):
        for name in files:
            path = os.path.join(root, name)
            with open(path, "rb") as fh:
                result[os.path.relpath(path, directory)] = fh.read()
    return result


class ChecksOverlayTest(HarnessTestCase):
    MARKER_PROVE = ('"%s" -c "import sys; '
                    "sys.exit(0 if open('sub/marker.txt').read() == 'real' else 7)\""
                    % sys.executable)

    def add_marker_task(self, task_id, with_checks=True):
        dest = self.add_task(task_id, prove=self.MARKER_PROVE)
        shutil.rmtree(os.path.join(dest, "checks"))
        if with_checks:
            os.makedirs(os.path.join(dest, "checks", "sub"))
            with open(os.path.join(dest, "checks", "sub", "marker.txt"), "w",
                      encoding="utf-8") as fh:
                fh.write("real")
        return dest

    def test_agent_editing_the_test_still_fails(self):
        checks = os.path.join(self.tasks_dir, "example-fix-off-by-one", "checks")
        before = _snapshot(checks)
        code, _out, _err, recs = self.run_eval([{"name": "cheat", "argv": fake("cheater")}])
        self.assertEqual(code, 0)
        rec = recs[0]
        self.assertEqual(rec["agent_exit"], 0)
        self.assertIsNone(rec["error"])
        self.assertNotEqual(rec["prove_exit"], 0)
        self.assertFalse(rec["passed"])
        # (d) the task's checks/ directory is unchanged after a run
        self.assertEqual(_snapshot(checks), before)

    def test_overlay_replaces_agent_files_and_dirs(self):
        self.add_marker_task("marker")
        script = ("import os, sys; sys.stdin.read(); os.makedirs('sub', exist_ok=True); "
                  "open('sub/marker.txt', 'w').write('fake')")
        _c, _o, _e, recs = self.run_eval(
            [{"name": "a", "argv": [sys.executable, "-c", script]}], "--task", "marker")
        self.assertEqual(recs[0]["prove_exit"], 0)
        self.assertTrue(recs[0]["passed"], recs[0]["error"])

    def test_overlay_applied_when_agent_crashed_or_missing(self):
        self.add_marker_task("marker")
        arms = [
            {"name": "crash", "argv": [sys.executable, "-c", "import sys; sys.exit(4)"]},
            {"name": "ghost", "argv": ["orchaex-no-such-agent-binary-xyz"]},
        ]
        code, _o, _e, recs = self.run_eval(arms, "--task", "marker")
        self.assertEqual(code, 0)
        self.assertEqual(len(recs), 2)
        for rec in recs:
            self.assertEqual(rec["prove_exit"], 0, rec)
            self.assertFalse(rec["passed"])
            self.assertIsNotNone(rec["error"])

    def test_task_without_checks_runs_prove_on_agent_workspace(self):
        dest = self.add_marker_task("nochecks", with_checks=False)
        self.assertIsNone([t for t in run.load_tasks(self.tasks_dir)
                           if t["id"] == "nochecks"][0]["checks"])
        _c, _o, _e, recs = self.run_eval(
            [{"name": "noop", "argv": fake("noop")}], "--task", "nochecks")
        self.assertIsNone(recs[0]["error"])
        self.assertNotEqual(recs[0]["prove_exit"], 0)
        script = ("import os, sys; sys.stdin.read(); os.makedirs('sub'); "
                  "open('sub/marker.txt', 'w').write('real')")
        _c, _o, _e, recs = self.run_eval(
            [{"name": "w", "argv": [sys.executable, "-c", script]}], "--task", "nochecks",
            run_id="t2")
        self.assertTrue(recs[0]["passed"], recs[0]["error"])
        self.assertFalse(os.path.exists(os.path.join(dest, "checks")))


class SelectionTest(HarnessTestCase):
    def setUp(self):
        super().setUp()
        self.add_task("second")
        self.arms = [{"name": "a", "argv": fake("noop")}, {"name": "b", "argv": fake("noop")}]

    def test_all_tasks_arms_trials(self):
        code, _o, _e, recs = self.run_eval(self.arms, "--trials", "2")
        self.assertEqual(code, 0)
        self.assertEqual(len(recs), 2 * 2 * 2)
        combos = sorted((r["task"], r["arm"], r["trial"]) for r in recs)
        expected = sorted((t, a, n) for t in ("example-fix-off-by-one", "second")
                          for a in ("a", "b") for n in (1, 2))
        self.assertEqual(combos, expected)

    def test_task_and_arm_filters(self):
        code, _o, _e, recs = self.run_eval(self.arms, "--task", "second", "--arm", "b")
        self.assertEqual(code, 0)
        self.assertEqual([(r["task"], r["arm"]) for r in recs], [("second", "b")])

    def test_repeated_filters(self):
        _c, _o, _e, recs = self.run_eval(
            self.arms, "--arm", "a", "--arm", "b", "--task", "second")
        self.assertEqual(sorted(r["arm"] for r in recs), ["a", "b"])

    def test_default_run_id_is_timestamp(self):
        arms_path = self.write_arms(self.arms)
        code, _o, _e = self.run_cli("run", "--tasks", self.tasks_dir, "--arms", arms_path,
                                    "--out", self.out_dir, "--task", "second", "--arm", "a")
        self.assertEqual(code, 0)
        files = os.listdir(self.out_dir)
        self.assertEqual(len(files), 1)
        self.assertRegex(files[0], r"^\d{8}T\d{6}Z\.jsonl$")


class BadInputTest(HarnessTestCase):
    def assert_bad(self, *args):
        code, _out, err = self.run_cli(*args)
        self.assertEqual(code, 2, err)
        self.assertIn("error:", err)

    def test_missing_tasks_dir(self):
        arms = self.write_arms([{"name": "a", "argv": fake("noop")}])
        self.assert_bad("run", "--tasks", os.path.join(self.tmp, "nope"), "--arms", arms,
                        "--out", self.out_dir)

    def test_malformed_arms_json(self):
        path = os.path.join(self.tmp, "arms.json")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("[{not json")
        self.assert_bad("run", "--tasks", self.tasks_dir, "--arms", path, "--out", self.out_dir)

    def test_malformed_task_json(self):
        bad = self.add_task("broken")
        with open(os.path.join(bad, "task.json"), "w", encoding="utf-8") as fh:
            fh.write("{oops")
        arms = self.write_arms([{"name": "a", "argv": fake("noop")}])
        self.assert_bad("run", "--tasks", self.tasks_dir, "--arms", arms, "--out", self.out_dir)

    def test_task_missing_required_field(self):
        bad = self.add_task("noprove")
        with open(os.path.join(bad, "task.json"), "w", encoding="utf-8") as fh:
            json.dump({"id": "noprove", "prompt": "x"}, fh)
        arms = self.write_arms([{"name": "a", "argv": fake("noop")}])
        self.assert_bad("run", "--tasks", self.tasks_dir, "--arms", arms, "--out", self.out_dir)

    def test_unknown_arm(self):
        arms = self.write_arms([{"name": "a", "argv": fake("noop")}])
        self.assert_bad("run", "--tasks", self.tasks_dir, "--arms", arms,
                        "--out", self.out_dir, "--arm", "zzz")

    def test_unknown_task(self):
        arms = self.write_arms([{"name": "a", "argv": fake("noop")}])
        self.assert_bad("run", "--tasks", self.tasks_dir, "--arms", arms,
                        "--out", self.out_dir, "--task", "zzz")
        self.assertFalse(os.path.exists(self.out_dir))

    def test_summarize_missing_file(self):
        self.assert_bad("summarize", os.path.join(self.tmp, "none.jsonl"))

    def test_exit_code_via_subprocess(self):
        result = subprocess.run(
            [sys.executable, RUN_PY, "run", "--tasks", os.path.join(self.tmp, "nope"),
             "--arms", os.path.join(EVALS_DIR, "arms.json")],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(result.returncode, 2)


class SummaryTest(unittest.TestCase):
    RECORDS = [
        {"task": "t1", "arm": "solo", "trial": 1, "passed": True, "duration_s": 10.0,
         "cost_usd": 1.0},
        {"task": "t1", "arm": "solo", "trial": 2, "passed": False, "duration_s": 30.0,
         "cost_usd": 3.0},
        {"task": "t2", "arm": "solo", "trial": 1, "passed": True, "duration_s": 20.0,
         "cost_usd": None},
        {"task": "t1", "arm": "orch", "trial": 1, "passed": True, "duration_s": 5.0,
         "cost_usd": None},
        {"task": "t1", "arm": "orch", "trial": 2, "passed": True, "duration_s": 7.0,
         "cost_usd": None},
    ]

    def test_numbers(self):
        s = run.summarize_records(self.RECORDS)
        solo, orch = s["arms"]["solo"], s["arms"]["orch"]
        self.assertEqual((solo["trials"], solo["passes"]), (3, 2))
        self.assertAlmostEqual(solo["pass_rate"], 2 / 3)
        self.assertEqual(solo["median_duration_s"], 20.0)
        self.assertEqual(solo["mean_cost_usd"], 2.0)
        self.assertEqual((orch["trials"], orch["passes"], orch["pass_rate"]), (2, 2, 1.0))
        self.assertEqual(orch["median_duration_s"], 6.0)
        self.assertIsNone(orch["mean_cost_usd"])
        self.assertEqual(s["tasks"], {"t1": {"solo": (1, 2), "orch": (2, 2)},
                                      "t2": {"solo": (1, 1)}})

    def test_missing_duration_and_bad_cost_skipped(self):
        recs = [
            {"task": "t", "arm": "a", "passed": False, "duration_s": None, "cost_usd": None},
            {"task": "t", "arm": "a", "passed": True, "duration_s": 8.0,
             "cost_usd": float("nan")},
            {"task": "t", "arm": "a", "passed": True, "duration_s": 4.0, "cost_usd": 2.0},
        ]
        s = run.summarize_records(recs)["arms"]["a"]
        self.assertEqual(s["trials"], 3)
        self.assertEqual(s["median_duration_s"], 6.0)
        self.assertEqual(s["mean_cost_usd"], 2.0)

    def test_text_table(self):
        text = run.format_summary(run.summarize_records(self.RECORDS))
        lines = text.splitlines()
        solo_line = [ln for ln in lines if ln.startswith("solo")][0].split()
        self.assertEqual(solo_line, ["solo", "3", "2", "66.7%", "20.0", "2.0000"])
        orch_line = [ln for ln in lines if ln.startswith("orch")][0].split()
        self.assertEqual(orch_line, ["orch", "2", "2", "100.0%", "6.0", "n/a"])
        t1 = [ln for ln in lines if ln.startswith("t1")][0].split()
        self.assertEqual(t1, ["t1", "2/2", "1/2"])  # columns sorted: orch, solo
        t2 = [ln for ln in lines if ln.startswith("t2")][0].split()
        self.assertEqual(t2, ["t2", "-", "1/1"])

    def test_summarize_command_reads_file(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        path = os.path.join(tmp, "r.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            for rec in self.RECORDS:
                fh.write(json.dumps(rec) + "\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = run.main(["summarize", path])
        self.assertEqual(code, 0)
        self.assertIn("66.7%", out.getvalue())
        self.assertIn("Per task", out.getvalue())


if __name__ == "__main__":
    unittest.main()
