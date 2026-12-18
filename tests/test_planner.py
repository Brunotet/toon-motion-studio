import json
import unittest

from tests import helpers  # noqa: F401
from tms.planner import extract_json, make_plan, rules_plan
from tms.schema import PlanError


class Fake:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), 0

    def chat(self, messages):
        self.calls += 1
        a = self.answers.pop(0) if self.answers else "garbage"
        if isinstance(a, Exception):
            raise a
        return a


GOOD = json.dumps({"title": "t", "shots": [{"motion": "a person waves", "duration_s": 3}]})


class PlannerTests(unittest.TestCase):
    def test_extract_variants(self):
        self.assertEqual(extract_json('<think>x {y}</think>```json\n{"a": "}"}\n```'), {"a": "}"})
        with self.assertRaises(ValueError):   # model ran out of tokens while still thinking
            extract_json('<think>never closed {"a":1}')
        self.assertEqual(extract_json('Sure! [1, 2] done'), [1, 2])
        with self.assertRaises(ValueError):
            extract_json("no json here")
        with self.assertRaises(ValueError):
            extract_json('{"a": [1, 2')

    def test_llm_success_first_try(self):
        b = Fake([GOOD])
        p = make_plan("any script", b)
        self.assertEqual(b.calls, 1)
        self.assertEqual(p.shots[0].motion, "a person waves")

    def test_llm_retries_then_succeeds(self):
        b = Fake(["nope", GOOD])
        p = make_plan("script", b, retries=2)
        self.assertEqual(b.calls, 2)
        self.assertEqual(len(p.shots), 1)

    def test_llm_always_fails_falls_back_to_rules(self):
        b = Fake([RuntimeError("down"), "junk", '{"shots": []}'])
        p = make_plan("She waves. He dances.", b, retries=2)
        self.assertEqual(b.calls, 3)
        self.assertEqual(len(p.shots), 2)

    def test_rules_planner(self):
        d = rules_plan("She waves hello. Then she dances wildly! The camera circles her.")
        motions = [s["motion"] for s in d["shots"]]
        self.assertEqual(motions, ["a person waves hello", "a person dances wildly"])
        for s in d["shots"]:
            self.assertGreaterEqual(s["duration_s"], 2.5)

    def test_empty_script(self):
        with self.assertRaises(PlanError):
            make_plan("   ")


if __name__ == "__main__":
    unittest.main()
