import json
import tempfile
import unittest
from pathlib import Path

from jobrunner.runner import WorkflowError, run_workflow


class RunnerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.workflow = self.directory / "jobs.json"
        self.cache = self.directory / "cache"
        self.numbers = self.directory / "numbers.txt"
        self.numbers.write_text("2\n3\n", encoding="utf-8")
        (self.directory / "note.txt").write_text("notes", encoding="utf-8")
        self.write_workflow([
            {"id": "report", "operation": "concat", "depends_on": ["total"]},
            {"id": "total", "operation": "sum-integers", "inputs": ["numbers.txt"]},
            {"id": "notes", "operation": "uppercase", "inputs": ["note.txt"]},
        ])

    def write_workflow(self, jobs):
        self.workflow.write_text(json.dumps({"jobs": jobs}), encoding="utf-8")

    def test_incremental_results_match_a_clean_build(self):
        initial = run_workflow(self.workflow, self.cache)
        self.assertEqual(list(initial), ["notes", "total", "report"])
        self.assertTrue(all(result["status"] == "executed" for result in initial.values()))
        repeated = run_workflow(self.workflow, self.cache)
        self.assertTrue(all(result["status"] == "cached" for result in repeated.values()))
        for data in ("9\n", "2\n5\n", "2\n3\n"):
            self.numbers.write_text(data, encoding="utf-8")
            incremental = run_workflow(self.workflow, self.cache)
            clean = run_workflow(self.workflow, self.directory / str(sum(map(int, data.splitlines()))))
            self.assertEqual(incremental["notes"]["status"], "cached")
            self.assertEqual(
                {name: result["output"] for name, result in incremental.items()},
                {name: result["output"] for name, result in clean.items()},
            )

    def test_failure_never_creates_a_reusable_result(self):
        self.numbers.write_text("not an integer\n", encoding="utf-8")
        for _ in range(2):
            failed = run_workflow(self.workflow, self.cache)
            self.assertEqual(failed["total"]["status"], "failed")
            self.assertEqual(failed["report"]["status"], "blocked")
            self.assertEqual(len(list(self.cache.glob("*.json"))), 1)
        self.numbers.write_text("12\n", encoding="utf-8")
        recovered = run_workflow(self.workflow, self.cache)
        self.assertEqual(recovered["total"]["status"], "executed")
        self.assertEqual(recovered["report"]["output"], "12\n")

    def test_corrupted_cache_is_recalculated(self):
        run_workflow(self.workflow, self.cache)
        for path in self.cache.glob("*.json"):
            path.write_text('{"output": "bad", "checksum": "wrong"}', encoding="utf-8")
        recovered = run_workflow(self.workflow, self.cache)
        self.assertEqual(recovered["report"], {"status": "executed", "output": "5\n"})

    def test_cycles_are_rejected_before_cache_creation(self):
        self.write_workflow([
            {"id": "a", "operation": "concat", "depends_on": ["b"]},
            {"id": "b", "operation": "concat", "depends_on": ["a"]},
        ])
        with self.assertRaisesRegex(WorkflowError, "Dependency cycle"):
            run_workflow(self.workflow, self.cache)
        self.assertFalse(self.cache.exists())


if __name__ == "__main__":
    unittest.main()
