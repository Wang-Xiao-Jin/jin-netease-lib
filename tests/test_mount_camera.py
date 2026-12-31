# -*- coding: utf-8 -*-
import unittest

from jin_netease_lib.mount_camera import MountCamera, upright


class Camera(object):
    def __init__(self):
        self.offset = (0.1, 0.2, 0.3)
        self.offsets = []
        self.rotations = []

    def GetCameraOffset(self):
        return self.offset

    def SetCameraOffset(self, offset):
        self.offsets.append(offset)
        return True

    def SetCameraRotation(self, rotation):
        self.rotations.append(rotation)
        return True


class MountCameraTest(unittest.TestCase):
    def test_cross_both_poles_in_each_perspective(self):
        for perspective in (0, 1, 2):
            camera = Camera()
            view = MountCamera(camera, (0, 0, 2))
            self.assertIsNone(view.update(perspective, None))
            self.assertEqual(view.update(perspective, (89.9, 15)), (92, 15))
            for angle in range(93, 270):
                pitch, yaw = upright(view.aim)
                self.assertEqual(view.update(perspective, (pitch+1, yaw)), ((angle+180)%360-180, 15))
            self.assertEqual(view.update(perspective, (-88, -165)), (-88, 15))
            self.assertEqual(camera.rotations[-1][-1], 0)
            view.clear()
            view.clear()
            self.assertEqual(camera.offsets, [(0.1, 0.2, 2.3), camera.offset])

    def test_view_change_while_inverted_restores_roll(self):
        camera = Camera()
        view = MountCamera(camera)
        view.update(1, (89.9, 0))
        self.assertEqual(view.update(2, (88, -155)), (92, 25))
        self.assertEqual(camera.rotations[-1], (-88, -155, 180))
        view.clear()
        self.assertEqual(camera.rotations[-1], (-88, -155, 0))
        self.assertIsNone(view.aim)
        self.assertFalse(camera.offsets)

    def test_ground_mount_and_rejected_rotation(self):
        camera = Camera()
        view = MountCamera(camera, allow_inversion=False)
        self.assertEqual(view.update(0, (-89.9, 0)), (-89.9, 0))
        self.assertFalse(camera.rotations)
        camera.SetCameraRotation = lambda rotation: False
        view = MountCamera(camera)
        view.update(0, (-80, 20))
        self.assertEqual(view.update(0, (-89.9, 20)), (-80, 20))
        self.assertEqual(view.aim, (-80, 20))

    def test_failed_offset_can_retry_without_saving_a_false_baseline(self):
        camera = Camera()
        view = MountCamera(camera, (0, 1, 0))
        camera.SetCameraOffset = lambda offset: False
        view.update(0, (0, 0))
        self.assertIsNone(view.offset)
        del camera.SetCameraOffset
        view.update(0, (0, 0))
        view.clear()
        self.assertEqual(camera.offsets, [(0.1, 1.2, 0.3), camera.offset])
