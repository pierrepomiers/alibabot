"""keepalive.sh sur des dépôts Git temporaires (aucun accès à GitHub)."""
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".github/scripts/keepalive.sh"
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}


class KeepaliveScriptTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git(self.root, "init", "-q", "--bare", "-b", "main", "origin.git")

    def git(self, cwd, *args, **env):
        return subprocess.run(["git", *args], cwd=cwd, env={**ENV, **env}, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, repo, days):
        d = f"{int(time.time() - days * 86400)} +0000"
        (repo / ".github").mkdir(exist_ok=True)
        (repo / ".github" / "f").write_text(str(time.time_ns()))
        self.git(repo, "add", "-A")
        self.git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "c",
                 GIT_AUTHOR_DATE=d, GIT_COMMITTER_DATE=d)

    def prepare(self, days):
        """Dépôt distant + clone superficiel, comme actions/checkout."""
        self.origin, seed, self.work = self.root / "origin.git", self.root / "seed", self.root / "work"
        self.git(self.root, "clone", "-q", str(self.origin), str(seed))
        self.git(seed, "checkout", "-q", "-B", "main")
        self.commit(seed, 400)
        self.commit(seed, days)
        self.git(seed, "push", "-q", "origin", "main")
        self.git(self.root, "clone", "-q", "--depth", "1", f"file://{self.origin}", str(self.work))
        self.seed = seed
        self.base = self.head()

    def head(self):
        return self.git(self.origin, "rev-parse", "main")

    def run_script(self):
        return subprocess.run([str(SCRIPT)], cwd=self.work, env=ENV, capture_output=True, text=True)

    def test_commit_recent(self):
        self.prepare(39.9)
        r = self.run_script()
        self.assertEqual((r.returncode, self.head()), (0, self.base), r.stderr)

    def test_commit_ancien(self):
        self.prepare(40.1)
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.git(self.origin, "rev-parse", "main^"), self.base)
        self.assertEqual(self.git(self.origin, "diff", "--name-only", "main^", "main"), ".github/keepalive")
        self.assertIn("[skip render]", self.git(self.origin, "log", "-1", "--format=%s", "main"))
        self.assertEqual(self.git(self.origin, "log", "-1", "--format=%an", "main"), "github-actions[bot]")
        # Relance immédiate : plus rien à faire
        head = self.head()
        self.assertEqual((self.run_script().returncode, self.head()), (0, head))

    def test_main_a_avance(self):
        self.prepare(50)
        self.commit(self.seed, 0)
        self.git(self.seed, "push", "-q", "origin", "main")
        head = self.head()
        r = self.run_script()
        self.assertEqual((r.returncode, self.head()), (0, head), r.stderr)

    def test_push_refuse_echec_visible(self):
        self.prepare(50)
        hook = self.origin / "hooks/pre-receive"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        r = self.run_script()
        self.assertEqual((r.returncode, self.head()), (1, self.base))
        self.assertIn("::error::", r.stdout)


if __name__ == "__main__":
    unittest.main()
