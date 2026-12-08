"""Bug 177: what a bounded job starts ends with it, a server that left its session and its environment too."""
import contextlib
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KERNEL = Path(__file__).resolve().parent
# A job's shell tool: it leaves a server in a session of its own, with no environment to know it by, and exits.
SERVER = ("import subprocess, sys\n"
          "server = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], env={},\n"
          "                          start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
          "open(sys.argv[1], 'w').write(str(server.pid))\n")
TOOL = f"import os, signal, subprocess, sys, time\nsubprocess.run([sys.executable, '-c', {SERVER!r}, sys.argv[1]])\n"
# The kernel's process, which runs the job given in argv under argv's clock and prints what it saw.
RUN = ("import subprocess, sys\nsys.path.insert(0, sys.argv[1])\nimport ceo_base\nsurvivors = []\n"
       "code = ceo_base.run_bounded([sys.executable, '-c', sys.argv[3], sys.argv[4]], '.', subprocess.DEVNULL,\n"
       "                            float(sys.argv[2]), survivors)\nprint(code, survivors)\n")
# The same beside a child of its own, as the tick has its agents: that child's exit stays its own to read.
BESIDE = ("agent = subprocess.Popen([sys.executable, '-c', 'raise SystemExit(7)'], start_new_session=True)\n",
          "print(agent.wait())\n")


@unittest.skipUnless(sys.platform == "linux", "only Linux lets a process adopt what is orphaned below it")
class Orphans(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.pid = Path(folder.name) / "pid"
        self.addCleanup(self.end_server)

    def end_server(self):
        if self.pid.exists() and self.running():
            os.kill(int(self.pid.read_text()), signal.SIGKILL)

    def running(self):
        with contextlib.suppress(ProcessLookupError):
            os.kill(int(self.pid.read_text()), 0)
            return True
        return False

    def kernel(self, job, timeout=60, script=RUN):
        ran = subprocess.run([sys.executable, "-B", "-c", script, str(KERNEL), str(timeout), job, str(self.pid)],
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        return ran.stdout.split("\n")[:-1]

    def test_a_finished_jobs_detached_server_is_ended(self):
        self.assertEqual(self.kernel(TOOL), ["0 []"])
        self.assertFalse(self.running())

    def test_a_job_past_its_clock_leaves_no_detached_server(self):
        self.assertEqual(self.kernel(TOOL + "time.sleep(60)\n", timeout=3), ["None []"])
        self.assertFalse(self.running())

    def test_a_server_the_job_ends_itself_does_not_linger_as_a_zombie(self):
        job = TOOL + ("pid = int(open(sys.argv[1]).read())\nos.kill(pid, signal.SIGKILL)\n"
                      "for _ in range(500):\n    try:\n        os.kill(pid, 0)\n    except ProcessLookupError:\n"
                      "        raise SystemExit(0)\n    time.sleep(0.02)\nraise SystemExit(1)\n")
        self.assertEqual(self.kernel(job), ["0 []"])

    def test_beside_a_child_of_its_own_nothing_is_adopted_or_collected(self):
        script = RUN.replace("survivors = []\n", "survivors = []\n" + BESIDE[0]) + BESIDE[1]
        self.assertEqual(self.kernel(TOOL + "time.sleep(1)\n", script=script), ["0 []", "7"])
        self.assertTrue(self.running())  # nothing says whose it is: it is not this job's to end


if __name__ == "__main__":
    unittest.main()
