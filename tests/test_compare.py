import unittest

from sidechain.compare import guard_comparison
from sidechain.model import Session, Task


def session(sid, project, cost, verified, code=2):
    tasks = [Task(session_id=sid, start=0, end=1, cost=cost / code, edits_ok=1,
                  last_test_passed=i < verified) for i in range(code)]
    return Session(session_id=sid, project=project, tasks=tasks)


class CompareTest(unittest.TestCase):
    def test_needs_markers(self):
        self.assertIsNone(guard_comparison([session("a", "/r", 1.0, 1)], {}))

    def test_not_enough_data(self):
        r = guard_comparison([session("a", "/r", 1.0, 1), session("b", "/r", 2.0, 1)], {"a": {}})
        self.assertFalse(r["ready"])
        self.assertEqual(r["verdict"], "not enough data")

    def test_cheaper_with_guard_is_kept(self):
        on = [session(f"on{i}", "/r", 1.0 + i * 0.05, 2) for i in range(8)]
        off = [session(f"off{i}", "/r", 2.0 + i * 0.05, 2) for i in range(8)]
        r = guard_comparison(on + off, {s.session_id: {} for s in on})
        self.assertTrue(r["ready"])
        self.assertLess(r["diff"], -0.4)
        self.assertLess(r["interval"][1], 0)
        self.assertEqual(r["verdict"], "keep")
        self.assertEqual([p["verdict"] for p in r["projects"]], ["keep"])

    def test_lower_verified_rate_rolls_back(self):
        on = [session(f"on{i}", "/r", 1.0, 1, code=4) for i in range(6)]
        off = [session(f"off{i}", "/r", 2.0, 4, code=4) for i in range(6)]
        r = guard_comparison(on + off, {s.session_id: {} for s in on})
        self.assertAlmostEqual(r["rate_diff"], -0.75)
        self.assertEqual(r["verdict"], "roll back")

    def test_noise_is_not_clear(self):
        costs = [1.0, 3.0, 1.5, 2.5, 2.0, 1.2]
        on = [session(f"on{i}", "/r", c, 2) for i, c in enumerate(costs)]
        off = [session(f"off{i}", "/r", c, 2) for i, c in enumerate(reversed(costs))]
        r = guard_comparison(on + off, {s.session_id: {} for s in on})
        self.assertEqual(r["verdict"], "not clear yet")


if __name__ == "__main__":
    unittest.main()
