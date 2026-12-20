"""How a courier's order calls its program: by the courier's own command, never by a name under [workers], which the
build would read as that builder."""
import json
import os
import unittest
from unittest import mock

import test_staff
from test_staff import ORDER_REST


class Calls(unittest.TestCase):
    """No filed Worker names a builder under [workers]."""
    setUp, run_member, book = test_staff.Courier.setUp, test_staff.Courier.run_member, test_staff.Courier.book
    file, shown = test_staff.Courier.file, test_staff.Courier.shown

    def test_a_courier_command_that_names_another_builder_files_nothing(self):
        target = self.tmp / "wrappers" / "fix"
        target.parent.mkdir(parents=True)
        target.write_text("#!/bin/sh\nexit 0\n")
        target.chmod(0o755)
        (self.tmp / "agent").mkdir()
        (self.tmp / "agent" / "fix").symlink_to(target)
        path = os.pathsep.join([str(self.tmp / "agent"), os.environ["PATH"]])
        with mock.patch.dict(os.environ, {"PATH": path}):  # the order's Worker `fix` would read the builder fix
            with (self.repo / "ceo.toml").open("a") as toml:
                toml.write(f"[workers]\nfix = {json.dumps(str(target))}\n")
            self.assertEqual(self.file("go", brief=f"# <title>\n{ORDER_REST}", command="fix"), 1)
        self.assertIn("Worker would read 'fix', a builder under [workers]", self.book()[-1]["result"])
        self.assertEqual(self.shown("ls-tree", "--name-only", "main", "orders/"), "")


if __name__ == "__main__":
    unittest.main()
