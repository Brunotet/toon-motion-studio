import unittest

from tests import helpers  # noqa: F401
from tms import bonemap, synth_bvh

ROBOT = {   # RobotExpressive-like: feet are control bones outside the leg chain, no hand bones
    "Bone": None, "FootL": "Bone", "FootR": "Bone", "Body": "Bone", "Hips": "Body",
    "Abdomen": "Hips", "Torso": "Abdomen", "Neck": "Torso", "Head": "Neck",
    "ShoulderL": "Torso", "UpperArmL": "ShoulderL", "LowerArmL": "UpperArmL",
    "ShoulderR": "Torso", "UpperArmR": "ShoulderR", "LowerArmR": "UpperArmR",
    "UpperLegL": "Hips", "LowerLegL": "UpperLegL", "UpperLegR": "Hips", "LowerLegR": "UpperLegR",
}


class StrayBoneTests(unittest.TestCase):
    def test_control_feet_are_not_mapped_as_legs(self):
        src = {n: p for n, p, _ in synth_bvh.JOINTS}
        m, _ = bonemap.map_bones(src, ROBOT)
        self.assertEqual(m["LeftUpLeg"], "UpperLegL")
        self.assertEqual(m["LeftLeg"], "LowerLegL")
        self.assertEqual(m["LeftArm"], "UpperArmL")
        self.assertEqual(m["LeftForeArm"], "LowerArmL")
        self.assertNotIn("FootL", m.values())
        self.assertEqual(bonemap.followers(ROBOT, m), {"FootL": "LowerLegL", "FootR": "LowerLegR"})


if __name__ == "__main__":
    unittest.main()
