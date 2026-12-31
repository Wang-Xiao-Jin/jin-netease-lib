# -*- coding: utf-8 -*-
import unittest

from jin_netease_lib.held_particle import HeldParticle, HeldProjection, camera_point


class Scene(object):
    def __init__(self):
        self.matrix = [(1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (2, 3, 8, 1)]
        self.created = []
        self.removed = []
        self.alive = True

    def GetQueryableBoneOrientation(self, bone):
        self.bone = bone
        return self.matrix

    def GetPosition(self):
        return (2, 3, 4)

    def GetForward(self):
        return (0, 0, 1)

    def GetFov(self):
        return 70

    def GetCameraRot(self):
        return (30, 135)

    def Create(self, effect, point):
        self.created.append((effect, point))
        return len(self.created)

    def SetPos(self, emitter, point):
        self.moved = (emitter, point)
        return self.alive

    def SetRot(self, emitter, rotation):
        self.rotated = (emitter, rotation)
        return True

    def Remove(self, emitter):
        self.removed.append(emitter)


class HeldParticleTest(unittest.TestCase):
    def setUp(self):
        self.scene = Scene()
        self.tip = HeldParticle(self.scene, 'demo:tip', (2, -1, 0), 4, 0, 70, 'leftitem')

    def test_rotated_bone_and_projection(self):
        matrix = [(0, 1, 0), (-1, 0, 0), (0, 0, 1), (2, 3, 8)]
        x, y, z = self.tip.project(matrix, 70)
        self.assertAlmostEqual(x, 1.5)
        self.assertAlmostEqual(y, -2.5)
        self.assertEqual(z, 4)
        self.assertLess(self.tip.project(matrix, 50)[0], x)
        self.assertIsNone(self.tip.project(matrix, 180))
        self.assertIsNone(self.tip.project(matrix[:3] + [(1, 2, -1)], 70))
        self.assertRaises(ValueError, HeldParticle, self.scene, 'demo:tip', (0, 0, 0), 0, 0, 70)

    def test_one_shot_projection_has_no_emitter(self):
        muzzle = HeldProjection((2, -1, 0), 4, 0, 70)
        self.assertEqual(muzzle.point(self.scene, self.scene), (1.875, 2.9375, 4.25))
        self.assertEqual(self.scene.bone, 'rightitem')
        self.scene.matrix = None
        self.assertIsNone(muzzle.point(self.scene, self.scene))
        self.assertEqual(self.scene.created, [])

    def test_follow_recreate_and_release(self):
        scene = self.scene
        self.assertEqual(self.tip.update(scene, scene), 1)
        self.assertEqual(scene.bone, 'leftitem')
        self.assertEqual(scene.created, [('demo:tip', (1.875, 2.9375, 4.25))])
        self.assertEqual(scene.rotated, (1, (-30, -45, 0)))
        scene.matrix[3] = (0, 1, 8, 1)
        self.assertEqual(self.tip.update(scene, scene), 1)
        self.assertEqual(scene.moved, (1, (1.9375, 3., 4.25)))
        scene.alive = False
        self.assertEqual(self.tip.update(scene, scene), 2)
        scene.matrix = None
        self.assertIsNone(self.tip.update(scene, scene))
        self.tip.clear()
        self.assertEqual(scene.removed, [1, 2])

    def test_vertical_view_and_missing_camera(self):
        self.assertEqual(camera_point((0, 0, 0), (0, 1, 0), (16, 0, 16)), (-1, 1, 0))
        self.assertEqual(camera_point(None, None, (0, 0, 0), 'missing'), 'missing')
        scene = self.scene
        scene.GetCameraRot = lambda: None
        self.assertIsNone(self.tip.update(scene, scene))
        self.assertFalse(scene.created)


if __name__ == '__main__':
    unittest.main()
