import unittest

from tests import helpers  # noqa: F401
from tms import bonemap, vrm

CMU = {"Hips": None, "LowerBack": "Hips", "Spine": "LowerBack", "Spine1": "Spine", "Neck": "Spine1",
       "Neck1": "Neck", "Head": "Neck1"}
for side, s in (("Left", "L"), ("Right", "R")):
    CMU.update({s + "HipJoint": "Hips", side + "UpLeg": s + "HipJoint", side + "Leg": side + "UpLeg",
                side + "Foot": side + "Leg", side + "ToeBase": side + "Foot", side + "Shoulder": "Spine1",
                side + "Arm": side + "Shoulder", side + "ForeArm": side + "Arm", side + "Hand": side + "ForeArm",
                side + "FingerBase": side + "Hand", s + "Thumb": side + "Hand"})


class VrmTests(unittest.TestCase):
    def test_table_and_cmu_mapping(self):
        names = list(vrm.CANONICAL)
        doc = {"nodes": [{"name": "node_" + n} for n in names],
               "extensions": {"VRMC_vrm": {"humanoid": {"humanBones": {n: {"node": i} for i, n in enumerate(names)}}}}}
        bones = vrm.humanoid_bones(doc)
        self.assertEqual(bones["leftUpperArm"], "node_leftUpperArm")
        m, _ = bonemap.map_bones(CMU, vrm.canonical_parents(bones))
        for src, tgt in (("Hips", "hips"), ("LeftUpLeg", "leftUpperLeg"), ("LeftLeg", "leftLowerLeg"),
                         ("LeftFoot", "leftFoot"), ("LeftArm", "leftUpperArm"), ("RightForeArm", "rightLowerArm"),
                         ("LowerBack", "spine"), ("Spine1", "upperChest"), ("Head", "head")):
            self.assertEqual(m[src], tgt)
        self.assertNotIn("LHipJoint", m)

    def test_optional_bones_are_skipped(self):
        parents = vrm.canonical_parents({"hips": "a", "spine": "b", "neck": "c"})
        self.assertEqual(parents["neck"], "spine")


if __name__ == "__main__":
    unittest.main()
