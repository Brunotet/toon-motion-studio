import unittest

from tests import helpers  # noqa: F401
from tms import bonemap, synth_bvh


def parents_from_synth():
    return {n: p for n, p, _ in synth_bvh.JOINTS}


MIXAMO = {
    "Hips": None, "Spine": "Hips", "Spine1": "Spine", "Spine2": "Spine1", "Neck": "Spine2", "Head": "Neck",
    "LeftShoulder": "Spine2", "LeftArm": "LeftShoulder", "LeftForeArm": "LeftArm", "LeftHand": "LeftForeArm",
    "LeftHandIndex1": "LeftHand", "RightShoulder": "Spine2", "RightArm": "RightShoulder",
    "RightForeArm": "RightArm", "RightHand": "RightForeArm",
    "LeftUpLeg": "Hips", "LeftLeg": "LeftUpLeg", "LeftFoot": "LeftLeg", "LeftToeBase": "LeftFoot",
    "RightUpLeg": "Hips", "RightLeg": "RightUpLeg", "RightFoot": "RightLeg", "RightToeBase": "RightFoot",
}
SMPL = {
    "pelvis": None, "left_hip": "pelvis", "right_hip": "pelvis", "spine1": "pelvis", "left_knee": "left_hip",
    "right_knee": "right_hip", "spine2": "spine1", "left_ankle": "left_knee", "right_ankle": "right_knee",
    "spine3": "spine2", "left_foot": "left_ankle", "right_foot": "right_ankle", "neck": "spine3",
    "left_collar": "spine3", "right_collar": "spine3", "head": "neck", "left_shoulder": "left_collar",
    "right_shoulder": "right_collar", "left_elbow": "left_shoulder", "right_elbow": "right_shoulder",
    "left_wrist": "left_elbow", "right_wrist": "right_elbow",
}
CESIUM = {   # glTF CesiumMan-style names: no 'hips' bone, root is a torso joint
    "Skeleton_torso_joint_1": None, "torso_joint_2": "Skeleton_torso_joint_1", "torso_joint_3": "torso_joint_2",
    "Skeleton_neck_joint_1": "torso_joint_3", "Skeleton_neck_joint_2": "Skeleton_neck_joint_1",
    "Skeleton_arm_joint_L__4_": "torso_joint_3", "Skeleton_arm_joint_L__3_": "Skeleton_arm_joint_L__4_",
    "Skeleton_arm_joint_L__2_": "Skeleton_arm_joint_L__3_",
    "Skeleton_arm_joint_R__4_": "torso_joint_3", "Skeleton_arm_joint_R__3_": "Skeleton_arm_joint_R__4_",
    "Skeleton_arm_joint_R__2_": "Skeleton_arm_joint_R__3_",
    "leg_joint_L_1": "Skeleton_torso_joint_1", "leg_joint_L_2": "leg_joint_L_1", "leg_joint_L_3": "leg_joint_L_2",
    "leg_joint_R_1": "Skeleton_torso_joint_1", "leg_joint_R_2": "leg_joint_R_1", "leg_joint_R_3": "leg_joint_R_2",
}


class BoneMapTests(unittest.TestCase):
    def test_root_fallback_does_not_double_map(self):
        m, roles = bonemap.map_bones(parents_from_synth(), CESIUM)
        self.assertEqual(m["Hips"], "Skeleton_torso_joint_1")
        self.assertEqual(roles["Hips"], "hips")
        self.assertEqual(m["Spine"], "torso_joint_2")
        self.assertEqual(m["Chest"], "torso_joint_3")
        self.assertEqual(len(set(m.values())), len(m), "no target bone mapped twice")
        self.assertEqual(m["LeftFoot"], "leg_joint_L_3")
        self.assertEqual(m["RightHand"], "Skeleton_arm_joint_R__2_")
        self.assertGreaterEqual(len(m), 14)

    def test_tokens(self):
        self.assertEqual(bonemap.tokens("mixamorig:LeftUpLeg"), ["mixamorig", "left", "up", "leg"])
        self.assertEqual(bonemap.tokens("Spine1"), ["spine", "1"])
        self.assertEqual(bonemap.side_of("left_hip"), "L")
        self.assertEqual(bonemap.side_of("RightArm"), "R")
        self.assertEqual(bonemap.side_of("Spine"), "")

    def test_segment_styles(self):
        s = bonemap.segment_style
        self.assertEqual(s("LeftForeArm"), "upper_arm")
        self.assertEqual(s("left_elbow"), "upper_arm")
        self.assertEqual(s("LeftHand"), "forearm")
        self.assertEqual(s("LeftLeg"), "thigh")
        self.assertEqual(s("LeftUpLeg"), "pelvis")
        self.assertEqual(s("LeftFoot"), "shin")
        self.assertEqual(s("LeftToeBase"), "foot")
        self.assertEqual(s("Head"), "neck")
        self.assertEqual(s("Head", is_end=True), "skip")
        self.assertEqual(s("LeftHand", is_end=True), "hand")
        self.assertEqual(s("LeftHandIndex1"), "finger")

    def test_every_style_has_radius(self):
        for name in ("pelvis", "torso", "neck", "clavicle", "upper_arm", "forearm", "hand", "thigh",
                     "shin", "foot", "finger", "default"):
            self.assertGreater(bonemap.bone_radius(name), 0)

    def test_map_smpl_to_mixamo(self):
        m, roles = bonemap.map_bones(SMPL, MIXAMO)
        self.assertEqual(m["pelvis"], "Hips")
        self.assertEqual(m["head"], "Head")
        self.assertEqual(m["left_shoulder"], "LeftArm")
        self.assertEqual(m["left_elbow"], "LeftForeArm")
        self.assertEqual(m["right_knee"], "RightLeg")
        self.assertEqual(m["left_collar"], "LeftShoulder")
        self.assertEqual(roles["pelvis"], "hips")
        self.assertEqual(roles["left_hip"], "L.leg0")
        self.assertEqual(len(set(m.values())), len(m), "no target bone mapped twice")

    def test_map_synth_to_mixamo(self):
        m, _ = bonemap.map_bones(parents_from_synth(), MIXAMO)
        self.assertEqual(m["Hips"], "Hips")
        self.assertEqual(m["LeftArm"], "LeftArm")
        self.assertEqual(m["LeftHand"], "LeftHand")
        self.assertEqual(m["RightFoot"], "RightFoot")
        self.assertEqual(m["Chest"], "Spine2")
        self.assertGreaterEqual(len(m), 15)

    def test_map_identity(self):
        m, _ = bonemap.map_bones(parents_from_synth(), parents_from_synth())
        self.assertTrue(all(k == v for k, v in m.items()))
        self.assertEqual(len(m), 17)


if __name__ == "__main__":
    unittest.main()
