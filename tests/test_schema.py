import unittest

from tests import helpers  # noqa: F401
from tms.schema import PlanError, validate_plan


class SchemaTests(unittest.TestCase):
    def test_minimal_and_aliases(self):
        p = validate_plan({"shots": ["a person waves", {"motion": "x", "camera": "back"},
                                     {"motion": "y", "camera": {"mode": "Zoom In"}}]})
        self.assertEqual(len(p.shots), 3)
        self.assertEqual((p.shots[1].camera.mode, p.shots[1].camera.start_angle_deg), ("static", 180.0))
        self.assertEqual(p.shots[2].camera.mode, "dolly_in")
        self.assertEqual(p.fps, 24)

    def test_clamps_instead_of_failing(self):
        p = validate_plan({"fps": 500, "shots": [{"motion": "m", "duration_s": 9999,
                                                  "camera": {"mode": "orbit", "distance": -3, "sweep_deg": "abc"}}]})
        self.assertEqual(p.fps, 60)
        self.assertEqual(p.shots[0].duration_s, 20.0)
        self.assertEqual(p.shots[0].camera.distance, 1.5)
        self.assertTrue(p.warnings)

    def test_total_length_cap(self):
        shots = [{"motion": f"m{i}", "duration_s": 10} for i in range(30)]
        p = validate_plan({"shots": shots}, max_total_s=35)
        self.assertLessEqual(p.total_s, 35.0001)

    def test_rejects_garbage(self):
        for bad in ({}, {"shots": []}, {"shots": [{"duration_s": 3}]}, "text", 5):
            with self.assertRaises(PlanError):
                validate_plan(bad)

    def test_list_input_and_unique_ids(self):
        p = validate_plan([{"id": "a", "motion": "m"}, {"id": "a", "motion": "n"}])
        self.assertEqual(len({s.id for s in p.shots}), 2)

    def test_bad_colour_falls_back(self):
        p = validate_plan({"shots": ["m"], "style": {"body_color": "red", "shade_steps": 99}})
        self.assertEqual(p.style.body_color, "#e8607a")
        self.assertEqual(p.style.shade_steps, 4)


if __name__ == "__main__":
    unittest.main()
