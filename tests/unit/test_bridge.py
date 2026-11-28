"""The bridge is development tooling: it runs commands in the VM from the host. It is
not part of the installed system, so its tests live apart from the daemon's."""
import tempfile
import unittest
from pathlib import Path

from bridge import agent, run


class Bridge(unittest.TestCase):
    def test_job_round_trip_through_the_shared_folder(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "inbox").mkdir()
            (root / "outbox").mkdir()
            out = run.submit('echo hello; echo shot > "$CHARACTEROS_OUT/shot.txt"; exit 3', bridge=root)
            self.assertEqual(agent.process_once(root / "inbox", root / "outbox", repo=root), 1)
            self.assertEqual(run.wait(out, 2)["exit_code"], 3)
            self.assertEqual((out / "output.log").read_text(), "hello\n")
            self.assertTrue((out / "shot.txt").exists())
            self.assertEqual(list((root / "inbox").glob("*")), [])

    def test_job_that_overruns_is_killed(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "inbox").mkdir()
            (root / "outbox").mkdir()
            out = run.submit("sleep 30", timeout=1, bridge=root)
            agent.process_once(root / "inbox", root / "outbox", repo=root)
            self.assertEqual(run.wait(out, 2)["exit_code"], "timeout")


if __name__ == "__main__":
    unittest.main()
