# -*- coding: utf-8 -*-
from math import copysign

from jin_netease_lib import space


def wrap(angle):
    return (angle + 180.0) % 360.0 - 180.0


def upright(aim):
    pitch, yaw = aim
    if abs(pitch) > 90:
        pitch = copysign(180 - abs(pitch), pitch)
        yaw = wrap(yaw + 180)
    return pitch, yaw


def camera_angles(aim, perspective):
    pitch, yaw = upright(aim)
    roll = 180.0 if abs(aim[0]) > 90 else 0.0
    return (-pitch, yaw, roll) if perspective == 2 else (pitch, wrap(yaw + 180), roll)


class MountCamera(object):
    """Let the native camera interpolate the mount and handle collisions."""
    def __init__(self, camera, offset_delta=(0, 0, 0), allow_inversion=True):
        self.offset_delta = tuple(offset_delta)
        self.allow_inversion = allow_inversion
        self.camera = camera
        self.offset = None
        self.aim = None
        self.perspective = None

    def clear(self):
        if self.aim and abs(self.aim[0]) > 90:
            self.camera.SetCameraRotation(camera_angles(upright(self.aim), self.perspective))
        if self.offset is not None:
            self.camera.SetCameraOffset(self.offset)
            self.offset = None
        self.aim = None
        self.perspective = None

    def update(self, perspective, look):
        if self.offset is None and any(self.offset_delta):
            offset = self.camera.GetCameraOffset()
            if offset and self.camera.SetCameraOffset(space.add(offset, self.offset_delta)):
                self.offset = offset
        if not look:
            return self.aim
        pitch, yaw = look
        # LockCamera disables mouse input in third person. Keep the native
        # camera attached, rolling it only when we cross a vertical pole.
        inverted = self.aim and abs(self.aim[0]) > 90
        correct = False
        if inverted:
            delta = pitch - upright(self.aim)[0]
            yaw = wrap(yaw + 180)
            pitch = self.aim[0]
            if abs(delta) > 0.002:
                pitch = wrap(pitch + delta)
                if abs(pitch) <= 90.1:
                    pitch = copysign(min(abs(pitch), 88.0), pitch)
                correct = True
            elif perspective != self.perspective:
                correct = True
        elif self.allow_inversion and abs(pitch) >= 89.7:
            # Bedrock clamps at about 89.9 degrees. Leave enough headroom for
            # the next mouse delta on the other side of the pole.
            pitch = copysign(92.0, pitch)
            correct = True
        self.perspective = perspective
        if correct and not self.camera.SetCameraRotation(camera_angles((pitch, yaw), perspective)):
            return self.aim or look
        self.aim = (pitch, yaw)
        return self.aim
