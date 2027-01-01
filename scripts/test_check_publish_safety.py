#!/usr/bin/env python3
"""check_publish_safety.pyの履歴の検査 (--history) の試験。

一時ディレクトリに作ったリポジトリへ検査のスクリプトを写し、コマンドとして流して終了コードと出力を見る。

    python scripts/test_check_publish_safety.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(os.environ.get("CHECK_UNDER_TEST", Path(__file__).resolve().parent / "check_publish_safety.py"))
# 検査が止める形の文字列。このファイル自身が検査に当たらないように、流すときに組み立てる
HOME_PATH = "/".join(["", "home", "sample-user", "work"])


class HistoryCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        (self.repo / "scripts").mkdir()
        shutil.copyfile(SCRIPT, self.repo / "scripts" / "check_publish_safety.py")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.commit("最初のコミット", note="base\n")

    def git(self, *args, ok=(0,)):
        r = subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True, text=True, encoding="utf-8")
        self.assertIn(r.returncode, ok, r.stdout + r.stderr)
        return r.stdout.strip()

    def commit(self, message, **files):
        for name, text in files.items():
            (self.repo / f"{name}.txt").write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")[:12]

    def check(self):
        r = subprocess.run([sys.executable, str(self.repo / "scripts" / "check_publish_safety.py"), "--history"],
                           capture_output=True, text=True, encoding="utf-8",
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        return r.returncode, r.stdout + r.stderr

    def assertFound(self, sha):
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn(f"history {sha}: {HOME_PATH.rsplit('/', 1)[0]}", out)

    def conflict(self, message, resolved):
        """同じ行を2つのブランチで変え、衝突をresolvedで解いたマージコミットを作る。"""
        self.git("checkout", "-q", "-b", "topic")
        self.commit("topicの変更", note="topic\n")
        self.git("checkout", "-q", "main")
        self.commit("mainの変更", note="main\n")
        self.git("merge", "-q", "--no-ff", "topic", ok=(1,))
        return self.commit(message, note=resolved)

    def test_clean_history_passes(self):
        self.conflict("topicを取り込む", "main\ntopic\n")
        code, out = self.check()
        self.assertEqual(code, 0, out)

    def test_line_added_then_removed(self):
        sha = self.commit("行を足す", note=HOME_PATH + "\n")
        self.commit("行を消す", note="base\n")
        self.assertFound(sha)

    def test_subject(self):
        self.assertFound(self.commit(f"{HOME_PATH}を直す"))

    def test_body(self):
        self.assertFound(self.commit(f"直した\n\n{HOME_PATH}で確かめた"))

    def test_body_line_that_looks_like_a_header(self):
        self.assertFound(self.commit(f"直した\n\ncommit {HOME_PATH}"))

    def test_merge_body(self):
        self.assertFound(self.conflict(f"topicを取り込む\n\n{HOME_PATH}で確かめた", "main\ntopic\n"))

    def test_line_written_while_resolving_a_merge(self):
        self.assertFound(self.conflict("topicを取り込む", HOME_PATH + "\n"))

    def octopus(self, message, **extra):
        """2つのブランチを1回で取り込む、親が3つのマージコミットを作る。"""
        for name in ("one", "two"):
            self.git("checkout", "-q", "-b", name, "main")
            self.commit(f"{name}の変更", **{name: f"{name}\n"})
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "--no-commit", "one", "two")
        sha = self.commit(message, **extra)
        self.assertEqual(len(self.git("log", "-1", "--format=%P").split()), 3)
        return sha

    def test_clean_merge_of_two_branches_at_once_passes(self):
        self.octopus("2つのブランチを取り込む")
        code, out = self.check()
        self.assertEqual(code, 0, out)

    def test_line_written_while_merging_two_branches_at_once(self):
        self.assertFound(self.octopus("2つのブランチを取り込む", note=HOME_PATH + "\n"))

    def test_body_of_a_merge_of_two_branches_at_once(self):
        self.assertFound(self.octopus(f"2つのブランチを取り込む\n\n{HOME_PATH}で確かめた"))

    def test_git_failure_is_not_a_pass(self):
        (self.repo / ".git" / "HEAD").unlink()
        code, out = self.check()
        self.assertNotEqual(code, 0, out)
        self.assertNotIn("検査通過", out)


if __name__ == "__main__":
    unittest.main()
