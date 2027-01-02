import importlib.machinery
import importlib.util
import os
import unittest

PLUGIN = os.path.join(
    os.path.dirname(__file__), "..", "plugins", "check_docker_containers"
)
loader = importlib.machinery.SourceFileLoader("check_docker_containers", PLUGIN)
check = importlib.util.module_from_spec(
    importlib.util.spec_from_loader(loader.name, loader)
)
loader.exec_module(check)


class BadContainers(unittest.TestCase):
    def test_healthy_starting_and_finished_jobs_are_fine(self):
        self.assertEqual(
            check.bad_containers(
                [
                    "a\trunning\tUp 3 days (healthy)",
                    "b\trunning\tUp 2 seconds (health: starting)",
                    "c\trunning\tUp 3 days",
                    "job\texited\tExited (0) 2 days ago",
                ]
            ),
            [],
        )

    def test_faults(self):
        self.assertEqual(
            check.bad_containers(
                [
                    "a\trunning\tUp 3 days (unhealthy)",
                    "b\texited\tExited (137) 2 days ago",
                    "c\trestarting\tRestarting (1) 5 seconds ago",
                    "d\tcreated\tCreated",
                ]
            ),
            ["a unhealthy", "b exited (137)", "c restarting", "d created"],
        )


if __name__ == "__main__":
    unittest.main()
