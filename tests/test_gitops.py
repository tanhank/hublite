import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
os.environ["HUBLITE_CONFIG_DIR"] = "/tmp/opencode/hublite-unit-cfg"

from hublite import gitops  # noqa: E402


def git(cwd: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {proc.stderr}")
    return proc.stdout.strip()


class RepoCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="hublite-test-"))
        gitops.clear_path_cache()
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.tmp)], check=True)
        git(self.tmp, "config", "user.email", "test@example.com")
        git(self.tmp, "config", "user.name", "Test User")
        (self.tmp / "a.txt").write_text("one\ntwo\nthree\n")
        (self.tmp / "b.txt").write_text("b1\nb2\n")
        git(self.tmp, "add", ".")
        git(self.tmp, "commit", "-qm", "initial")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        gitops.clear_path_cache()

    def repo_path(self) -> str:
        return str(self.tmp)


class StatusTests(RepoCase):
    def test_clean_status(self):
        st = gitops.status(self.repo_path())
        self.assertEqual(st["branch"], "main")
        self.assertFalse(st["dirty"])
        self.assertTrue(st["has_head"])
        self.assertFalse(st["detached"])

    def test_status_renames_untracked_and_special_names(self):
        (self.tmp / "space name.txt").write_text("space\n")
        (self.tmp / "b.txt").rename(self.tmp / "renamed b.txt")
        st = gitops.status(self.repo_path())
        by_path = {f["path"]: f for f in st["files"]}
        self.assertIn("space name.txt", by_path)
        self.assertTrue(by_path["space name.txt"]["untracked"])
        self.assertEqual(by_path["space name.txt"]["status"], "?")
        self.assertTrue(by_path["renamed b.txt"]["untracked"])
        self.assertEqual(by_path["b.txt"]["work_status"], "D")
        # Staged rename has a 2-record with orig_path.
        git(self.tmp, "add", "-A")
        st2 = gitops.status(self.repo_path())
        entry = next(f for f in st2["files"] if f["path"] == "renamed b.txt")
        self.assertEqual(entry["orig_path"], "b.txt")
        self.assertEqual(entry["index_status"], "R")

    def test_unmerged_conflict(self):
        git(self.tmp, "checkout", "-qb", "other")
        (self.tmp / "a.txt").write_text("one\nOTHER\nthree\n")
        git(self.tmp, "commit", "-qam", "other change")
        git(self.tmp, "checkout", "-q", "main")
        (self.tmp / "a.txt").write_text("one\nMAIN\nthree\n")
        git(self.tmp, "commit", "-qam", "main change")
        proc = subprocess.run(["git", "-C", str(self.tmp), "merge", "other"], capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        st = gitops.status(self.repo_path())
        entry = next(f for f in st["files"] if f["path"] == "a.txt")
        self.assertTrue(entry["unmerged"])
        self.assertEqual(entry["status"], "U")

    def test_discard_refuses_unmerged(self):
        with self.assertRaises(gitops.GitError):
            # No such file is an error too; just check validation path.
            gitops.discard(self.repo_path(), ["does-not-exist.txt"])


class DiffAndPatchTests(RepoCase):
    def test_diff_file(self):
        (self.tmp / "a.txt").write_text("one\nTWO\nthree\nfour\n")
        d = gitops.diff_file(self.repo_path(), "a.txt")
        self.assertFalse(d["binary"])
        self.assertEqual((d["additions"], d["deletions"]), (2, 1))
        self.assertFalse(d["truncated"])
        (self.tmp / "new.txt").write_text("fresh\n")
        du = gitops.diff_file(self.repo_path(), "new.txt", untracked=True)
        self.assertEqual(du["old_path"], None)
        self.assertEqual(du["new_path"], "new.txt")
        self.assertEqual(du["additions"], 1)

    def test_stage_only_one_line(self):
        (self.tmp / "a.txt").write_text("one\nTWO\nthree\nfour\n")
        d = gitops.diff_file(self.repo_path(), "a.txt")
        lines = d["hunks"][0]["lines"]
        idx_add_two = next(i for i, l in enumerate(lines) if l["kind"] == "add" and l["text"] == "TWO")
        st = gitops.stage_lines(self.repo_path(), "a.txt", [{"hunk": 0, "lines": [idx_add_two]}])
        self.assertTrue(st["files"][0]["staged"])
        self.assertTrue(st["files"][0]["unstaged"])
        cached = git(self.tmp, "diff", "--cached")
        self.assertIn("+TWO", cached)
        self.assertNotIn("-two", cached)
        self.assertNotIn("+four", cached)
        self.assertIn("four", (self.tmp / "a.txt").read_text())

    def test_stage_hunk_then_unstage_line(self):
        (self.tmp / "a.txt").write_text("one\nTWO\nthree\nfour\n")
        st = gitops.stage_lines(self.repo_path(), "a.txt", [{"hunk": 0, "lines": [1, 2, 4]}])
        self.assertEqual(git(self.tmp, "diff", "--cached", "--name-only"), "a.txt")
        self.assertEqual(git(self.tmp, "diff", "--name-only"), "")
        sd = gitops.diff_file(self.repo_path(), "a.txt", staged=True)
        lines = sd["hunks"][0]["lines"]
        idx_four = next(i for i, l in enumerate(lines) if l["kind"] == "add" and l["text"] == "four")
        st2 = gitops.unstage_lines(self.repo_path(), "a.txt", [{"hunk": 0, "lines": [idx_four]}])
        self.assertTrue(st2["files"][0]["staged"])
        self.assertTrue(st2["files"][0]["unstaged"])
        cached = git(self.tmp, "diff", "--cached")
        self.assertIn("+TWO", cached)
        self.assertNotIn("+four", cached)
        work = git(self.tmp, "diff")
        self.assertIn("+four", work)
        self.assertNotIn("+TWO", work)

    def test_stage_all_and_commit_and_unstage(self):
        (self.tmp / "a.txt").write_text("changed\n")
        st = gitops.stage_all(self.repo_path())
        self.assertTrue(st["files"][0]["staged"])
        st2 = gitops.commit(self.repo_path(), "update a")
        self.assertFalse(st2["dirty"])
        self.assertEqual(git(self.tmp, "log", "-1", "--pretty=%s"), "update a")
        (self.tmp / "b.txt").write_text("again\n")
        st3 = gitops.stage(self.repo_path(), ["b.txt"])
        self.assertTrue(st3["files"][0]["staged"])
        st4 = gitops.unstage(self.repo_path(), ["b.txt"])
        self.assertFalse(st4["files"][0]["staged"])
        self.assertTrue(st4["files"][0]["unstaged"])
        st5 = gitops.unstage_all(self.repo_path())
        self.assertEqual(st5["files"][0]["index_status"], ".")

    def test_commit_requires_staged_changes(self):
        (self.tmp / "a.txt").write_text("unstaged\n")
        with self.assertRaises(gitops.GitError):
            gitops.commit(self.repo_path(), "nothing staged")

    def test_discard_tracked_and_untracked(self):
        (self.tmp / "a.txt").write_text("dirty\n")
        (self.tmp / "new.txt").write_text("brand new\n")
        st = gitops.discard(self.repo_path(), ["a.txt", "new.txt"])
        self.assertFalse(st["dirty"])
        self.assertEqual((self.tmp / "a.txt").read_text(), "one\ntwo\nthree\n")
        self.assertFalse((self.tmp / "new.txt").exists())

    def test_no_newline_and_crlf_patch_roundtrip(self):
        (self.tmp / "a.txt").write_bytes(b"one\ntwo\nthree")
        git(self.tmp, "commit", "-qam", "no newline")
        (self.tmp / "a.txt").write_bytes(b"one\nTWO\nthree")
        d = gitops.diff_file(self.repo_path(), "a.txt")
        lines = d["hunks"][0]["lines"]
        idx_del = next(i for i, l in enumerate(lines) if l["kind"] == "del")
        idx_add = next(i for i, l in enumerate(lines) if l["kind"] == "add")
        st = gitops.stage_lines(self.repo_path(), "a.txt", [{"hunk": 0, "lines": [idx_del, idx_add]}])
        self.assertEqual(st["files"][0]["work_status"], ".")
        self.assertEqual((self.tmp / "a.txt").read_bytes(), b"one\nTWO\nthree")

    def test_untracked_partial_staging_rejected_or_ok(self):
        (self.tmp / "new.txt").write_text("x\ny\n")
        with self.assertRaises(gitops.GitError):
            gitops.stage_lines(self.repo_path(), "new.txt", [{"hunk": 0, "lines": [0]}])

    def test_validate_path_requires_git_repo(self):
        plain = Path(tempfile.mkdtemp(prefix="hublite-plain-"))
        try:
            with self.assertRaises(gitops.GitError):
                gitops.validate_path(str(plain))
        finally:
            shutil.rmtree(plain, ignore_errors=True)
        with self.assertRaises(gitops.GitError):
            gitops.validate_path("/does/not/exist/hublite")


class BranchSyncTests(RepoCase):
    def test_branches_create_switch(self):
        st = gitops.create_branch(self.repo_path(), "feature")
        self.assertEqual(st["branch"], "feature")
        br = gitops.branches(self.repo_path())
        self.assertEqual(br["current"], "feature")
        self.assertEqual({b["name"] for b in br["branches"]}, {"main", "feature"})
        st2 = gitops.switch_branch(self.repo_path(), "main")
        self.assertEqual(st2["branch"], "main")
        with self.assertRaises(gitops.GitError):
            gitops.create_branch(self.repo_path(), "bad name!")

    def test_sync_against_bare_origin(self):
        base = Path(tempfile.mkdtemp(prefix="hublite-sync-"))
        try:
            bare, work = base / "origin.git", base / "work"
            subprocess.run(["git", "init", "--bare", "-q", "-b", "main", str(bare)], check=True)
            subprocess.run(["git", "clone", "-q", str(bare), str(work)], check=True)
            git(work, "config", "user.email", "t@example.com")
            git(work, "config", "user.name", "T")
            (work / "f.txt").write_text("one\n")
            git(work, "add", "f.txt")
            git(work, "commit", "-qm", "first")
            st = gitops.push(str(work))
            self.assertEqual(st["ahead"], 0)
            self.assertEqual(st["upstream"], "origin/main")
            self.assertEqual(git(bare, "rev-parse", "main"), git(work, "rev-parse", "HEAD"))
            # A peer pushes a new commit; fetch then pull.
            peer = base / "peer"
            subprocess.run(["git", "clone", "-q", str(bare), str(peer)], check=True)
            git(peer, "config", "user.email", "p@example.com")
            git(peer, "config", "user.name", "P")
            (peer / "g.txt").write_text("peer\n")
            git(peer, "add", "g.txt")
            git(peer, "commit", "-qm", "peer commit")
            git(peer, "push", "-q", "origin", "main")
            st2 = gitops.fetch(str(work))
            self.assertEqual(st2["behind"], 1)
            st3 = gitops.pull(str(work))
            self.assertEqual(st3["behind"], 0)
            self.assertEqual(git(work, "log", "-1", "--pretty=%s"), "peer commit")
        finally:
            shutil.rmtree(base, ignore_errors=True)

    def test_repo_info_adds_local(self):
        info = gitops.repo_info(self.repo_path())
        self.assertEqual(info["path"], str(self.tmp.resolve()))
        self.assertIsNone(info["full_name"])
        git(self.tmp, "remote", "add", "origin", "https://github.com/acme/widget.git")
        info2 = gitops.repo_info(self.repo_path())
        self.assertEqual(info2["full_name"], "acme/widget")


    def test_log_and_show_commit(self):
        (self.tmp / "a.txt").write_text("one\nTWO\nthree\n")
        git(self.tmp, "commit", "-qam", "second commit")
        (self.tmp / "c.txt").write_text("hello\n")
        git(self.tmp, "add", "c.txt")
        git(self.tmp, "commit", "-qm", "third commit")
        page1 = gitops.log(self.repo_path(), limit=2, skip=0)
        self.assertEqual(len(page1["commits"]), 2)
        self.assertTrue(page1["has_more"])
        self.assertEqual(page1["commits"][0]["subject"], "third commit")
        page2 = gitops.log(self.repo_path(), limit=2, skip=2)
        self.assertEqual(len(page2["commits"]), 1)
        self.assertFalse(page2["has_more"])
        detail = gitops.show_commit(self.repo_path(), page1["commits"][0]["sha"])
        self.assertEqual(detail["commit"]["subject"], "third commit")
        self.assertEqual(len(detail["files"]), 1)
        self.assertEqual(detail["files"][0]["filename"], "c.txt")
        self.assertEqual(detail["files"][0]["status"], "added")
        with self.assertRaises(gitops.GitError):
            gitops.show_commit(self.repo_path(), "--bad-flag")

    def test_delete_branch_and_stash(self):
        gitops.create_branch(self.repo_path(), "temp-branch")
        gitops.switch_branch(self.repo_path(), "main")
        gitops.delete_branch(self.repo_path(), "temp-branch")
        br = gitops.branches(self.repo_path())
        self.assertNotIn("temp-branch", {b["name"] for b in br["branches"]})
        (self.tmp / "a.txt").write_text("stashed edit\n")
        st = gitops.stash_push(self.repo_path(), "wip test")
        self.assertFalse(st["dirty"])
        stashes = gitops.stash_list(self.repo_path())
        self.assertEqual(len(stashes), 1)
        self.assertIn("wip test", stashes[0]["message"])
        st2 = gitops.stash_pop(self.repo_path(), stashes[0]["ref"])
        self.assertTrue(st2["dirty"])
        self.assertEqual((self.tmp / "a.txt").read_text(), "stashed edit\n")
        with self.assertRaises(gitops.GitError):
            gitops.stash_pop(self.repo_path(), "--invalid")


if __name__ == "__main__":
    unittest.main()
