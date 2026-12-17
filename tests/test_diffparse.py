import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

from hublite import diffparse  # noqa: E402


SAMPLE = """diff --git a/a.txt b/a.txt
index 111..222 100644
--- a/a.txt
+++ b/a.txt
@@ -1,3 +1,4 @@
 one
-two
+TWO
 three
+four
"""

NO_NEWLINE = """diff --git a/f.txt b/f.txt
--- a/f.txt
+++ b/f.txt
@@ -1,2 +1,2 @@
 alpha
-beta
\\ No newline at end of file
+BETA
"""

CRLF = "diff --git a/c.txt b/c.txt\r\n--- a/c.txt\r\n+++ b/c.txt\r\n@@ -1,2 +1,2 @@\r\n one\r\n-two\r\n+TWO\r\n"


class DiffParseTests(unittest.TestCase):
    def test_normal_hunks(self):
        d = diffparse.parse_git_diff(SAMPLE)
        self.assertEqual(d["old_path"], "a.txt")
        self.assertEqual(d["new_path"], "a.txt")
        self.assertEqual((d["additions"], d["deletions"]), (2, 1))
        h = d["hunks"][0]
        self.assertEqual((h["old_start"], h["old_lines"], h["new_start"], h["new_lines"]), (1, 3, 1, 4))
        kinds = [ln["kind"] for ln in h["lines"]]
        self.assertEqual(kinds, ["ctx", "del", "add", "ctx", "add"])
        self.assertEqual(h["lines"][1]["old_no"], 2)
        self.assertEqual(h["lines"][2]["new_no"], 2)

    def test_no_newline_marker(self):
        d = diffparse.parse_git_diff(NO_NEWLINE)
        lines = d["hunks"][0]["lines"]
        self.assertEqual([ln["kind"] for ln in lines], ["ctx", "del", "add"])
        self.assertTrue(lines[1].get("no_newline"))
        self.assertFalse(lines[2].get("no_newline"))
        patch = diffparse.build_patch(d["old_path"], d["new_path"], d["hunks"])
        self.assertIn("-beta\n\\ No newline at end of file\n+BETA\n", patch)

    def test_crlf_preserved(self):
        # Lines are split on \n only, so \r stays in the line text.
        text = "diff --git a/c.txt b/c.txt\n--- a/c.txt\n+++ b/c.txt\n@@ -1,2 +1,2 @@\n one\r\n-two\r\n+TWO\r\n"
        d = diffparse.parse_git_diff(text)
        h = d["hunks"][0]
        self.assertEqual(h["lines"][0]["text"], "one\r")
        self.assertEqual(h["lines"][1]["text"], "two\r")
        patch = diffparse.build_patch(d["old_path"], d["new_path"], d["hunks"])
        self.assertIn("-two\r\n", patch)
        self.assertIn("+TWO\r\n", patch)

    def test_additions_only_and_deletions_only(self):
        add_only = "--- a/n.txt\n+++ b/n.txt\n@@ -0,0 +1,2 @@\n+one\n+two\n"
        d = diffparse.parse_git_diff(add_only)
        h = d["hunks"][0]
        self.assertEqual((h["old_lines"], h["new_lines"]), (0, 2))
        self.assertEqual([ln["kind"] for ln in h["lines"]], ["add", "add"])
        del_only = "--- a/d.txt\n+++ b/d.txt\n@@ -1,2 +0,0 @@\n-one\n-two\n"
        d2 = diffparse.parse_git_diff(del_only)
        h2 = d2["hunks"][0]
        self.assertEqual((h2["old_lines"], h2["new_lines"]), (2, 0))
        self.assertEqual([ln["kind"] for ln in h2["lines"]], ["del", "del"])

    def test_blank_context_line_without_leading_space(self):
        text = "--- a/b.txt\n+++ b/b.txt\n@@ -1,3 +1,3 @@\n a\n\n-b\n+B\n"
        d = diffparse.parse_git_diff(text)
        kinds = [ln["kind"] for ln in d["hunks"][0]["lines"]]
        self.assertEqual(kinds, ["ctx", "ctx", "del", "add"])
        self.assertEqual(d["hunks"][0]["lines"][1]["text"], "")

    def test_binary_and_rename(self):
        binary = "diff --git a/img.png b/img.png\nBinary files a/img.png and b/img.png differ\n"
        d = diffparse.parse_git_diff(binary)
        self.assertTrue(d["binary"])
        self.assertEqual(d["hunks"], [])
        renamed = "diff --git a/old.txt b/new.txt\nsimilarity index 100%\nrename from old.txt\nrename to new.txt\n"
        d2 = diffparse.parse_git_diff(renamed)
        self.assertTrue(d2["empty"])
        self.assertEqual(diffparse.stats(d2["hunks"]), (0, 0))

    def test_quoted_paths_stripped(self):
        text = 'diff --git "a/a b.txt" "b/a b.txt"\n--- "a/a b.txt"\n+++ "b/a b.txt"\n@@ -1 +1 @@\n-x\n+y\n'
        d = diffparse.parse_git_diff(text)
        self.assertEqual(d["old_path"], "a b.txt")
        self.assertEqual(d["new_path"], "a b.txt")

    def test_truncate_diff_on_line_boundary(self):
        text = "line1\nline2\nline3\n"
        out, truncated = diffparse.truncate_diff(text, 12)
        self.assertTrue(truncated)
        self.assertEqual(out, "line1\nline2\n")
        out2, truncated2 = diffparse.truncate_diff("short", 100)
        self.assertFalse(truncated2)
        self.assertEqual(out2, "short")
        out3, truncated3 = diffparse.truncate_diff("nolinebreaks", 5)
        self.assertEqual(out3, "")
        self.assertTrue(truncated3)

    def test_huge_input(self):
        lines = ["--- a/h.txt", "+++ b/h.txt", "@@ -1,1 +1,20001 @@", " ctx"]
        lines.extend(f"+line {i}" for i in range(20000))
        d = diffparse.parse_git_diff("\n".join(lines) + "\n")
        self.assertEqual(d["additions"], 20000)
        self.assertEqual(len(d["hunks"]), 1)

    def test_build_patch_subset_recomputes_headers(self):
        d = diffparse.parse_git_diff(SAMPLE)
        # Keep only the "TWO" addition (line index 2). The unselected
        # deletion stays in the old file, so it becomes a context line.
        patch = diffparse.build_patch(d["old_path"], d["new_path"], d["hunks"], {0: {2}})
        self.assertIn("@@ -1,3 +1,4 @@", patch)
        self.assertIn(" two\n", patch)
        self.assertNotIn("-two", patch)
        self.assertIn("+TWO", patch)
        self.assertNotIn("+four", patch)

    def test_build_patch_partial_start_offset(self):
        text = "--- a/x\n+++ b/x\n@@ -5,4 +5,5 @@\n ctx\n-old\n+new\n ctx2\n+tail\n"
        d = diffparse.parse_git_diff(text)
        # Select only the "tail" addition (line index 4).
        patch = diffparse.build_patch("x", "x", d["hunks"], {0: {4}})
        self.assertIn("@@ -5,3 +5,4 @@", patch)
        self.assertIn("+tail", patch)
        self.assertNotIn("+new", patch)
        self.assertIn(" old\n", patch)

    def test_reverse_diff_swaps_sides(self):
        d = diffparse.parse_git_diff(SAMPLE)
        old, new, hunks = diffparse.reverse_diff(d)
        self.assertEqual(old, "a.txt")
        self.assertEqual(new, "a.txt")
        kinds = [ln["kind"] for ln in hunks[0]["lines"]]
        self.assertEqual(kinds, ["ctx", "add", "del", "ctx", "del"])
        patch = diffparse.build_patch(old, new, hunks, {0: {2}})  # unstage "TWO" (idx 2 after reversal)
        self.assertIn("@@ -1,4 +1,3 @@", patch)
        self.assertIn("-TWO", patch)
        self.assertNotIn("+two", patch)
        self.assertIn(" one", patch)

    def test_apply_patch_rejects_empty_selection(self):
        d = diffparse.parse_git_diff(SAMPLE)
        with self.assertRaises(ValueError):
            diffparse.build_patch(d["old_path"], d["new_path"], d["hunks"], {})


if __name__ == "__main__":
    unittest.main()
