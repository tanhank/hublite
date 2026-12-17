import os
import shutil
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
CFG = Path("/tmp/opencode/hublite-unit-cfg")
os.environ["HUBLITE_CONFIG_DIR"] = str(CFG)

from hublite import state  # noqa: E402


class StateTests(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(CFG, ignore_errors=True)
        state.reset_cache()

    def test_remember_repo_dedupes_and_caps(self):
        for i in range(15):
            state.remember_repo({"owner": {"login": "o"}, "name": f"r{i}"})
        data = state.load()
        self.assertEqual(len(data["recent"]), 12)
        self.assertEqual(data["recent"][0]["full_name"], "o/r14")
        state.remember_repo({"owner": "o", "name": "r14", "description": "updated"})
        data = state.load()
        self.assertEqual(data["recent"][0]["description"], "updated")
        self.assertEqual(sum(1 for r in data["recent"] if r["full_name"] == "o/r14"), 1)

    def test_add_and_remove_local(self):
        for i in range(22):
            state.add_local({"path": f"/tmp/p{i}", "name": f"p{i}"})
        data = state.load()
        self.assertEqual(len(data["locals"]), 20)
        state.add_local({"path": "/tmp/p21", "name": "renamed"})
        data = state.load()
        self.assertEqual(len(data["locals"]), 20)
        self.assertEqual(data["locals"][0]["name"], "renamed")
        state.remove_local("/tmp/p21")
        self.assertFalse(any(l["path"] == "/tmp/p21" for l in state.load()["locals"]))

    def test_concurrent_updates_do_not_lose_entries(self):
        errors = []

        def add(i):
            try:
                state.add_local({"path": f"/tmp/c{i}", "name": f"c{i}"})
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

        threads = [threading.Thread(target=add, args=(i,)) for i in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        data = state.load()
        self.assertEqual(len(data["locals"]), 12)
        self.assertEqual({l["path"] for l in data["locals"]}, {f"/tmp/c{i}" for i in range(12)})

    def test_load_returns_copy(self):
        state.add_local({"path": "/tmp/x", "name": "x"})
        data = state.load()
        data["locals"].clear()
        self.assertEqual(len(state.load()["locals"]), 1)


if __name__ == "__main__":
    unittest.main()
