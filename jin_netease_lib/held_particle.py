# -*- coding: utf-8 -*-
"""First-person particles anchored to an animated player bone. No event registration."""
from math import radians, tan

from jin_netease_lib import space


def camera_point(eye, forward, offset, fallback=None):
    """Convert (right, up, forward) in model units to a world position in blocks."""
    if not eye or not isinstance(forward, (list, tuple)) or len(forward) != 3:
        return fallback
    right = space.unit(space.cross(forward, (0, 1, 0)), (-1, 0, 0))
    up = space.cross(right, forward)
    point = eye
    for axis, amount in zip((right, up, forward), offset):
        point = space.add(point, space.scale(axis, amount / 16.0))
    return point


class HeldProjection(object):
    """Project a held locator without creating or retaining any particle effect."""

    def __init__(self, offset, depth, eye_y, hand_fov, bone='rightitem'):
        if depth <= 0 or not 0 < hand_fov < 180 or len(offset) != 3:
            raise ValueError('Expected a positive depth, a hand FOV in (0, 180) and an XYZ offset')
        self.offset = tuple(offset)
        self.depth = float(depth)
        self.eye_y = eye_y
        self.hand_scale = self.depth / tan(radians(hand_fov * 0.5))
        self.bone = bone

    def project(self, matrix, fov):
        """Return the camera offset, or None if the bone cannot be projected."""
        if not matrix or len(matrix) != 4 or not fov or not 0 < fov < 180:
            return None
        # Player matrices store translation in the last row and use positive Y down.
        x, y, z = [matrix[3][k] + sum(matrix[j][k] * v for j, v in enumerate(self.offset))
                   for k in range(3)]
        if z <= 0.01:
            return None
        scale = self.hand_scale * tan(radians(fov * 0.5)) / z
        return x * scale, (self.eye_y - y) * scale, self.depth

    def point(self, render, camera):
        """Sample the current pose once, e.g. when a projectile leaves the hand."""
        matrix = render.GetQueryableBoneOrientation(self.bone)
        offset = self.project(matrix, camera.GetFov()) if matrix else None
        return camera_point(camera.GetPosition(), camera.GetForward(), offset) if offset else None


class HeldParticle(HeldProjection):
    """One native emitter. Call update on visible render frames and clear on exit."""

    def __init__(self, particles, effect, offset, depth, eye_y, hand_fov, bone='rightitem'):
        HeldProjection.__init__(self, offset, depth, eye_y, hand_fov, bone)
        self.particles = particles
        self.effect = effect
        self.emitter = None

    def update(self, render, camera):
        point = self.point(render, camera)
        angles = camera.GetCameraRot() if point else None
        if not angles:
            self.clear()
            return None
        if self.emitter and not self.particles.SetPos(self.emitter, point):
            self.clear()
        if not self.emitter:
            self.emitter = self.particles.Create(self.effect, point) or None
        if self.emitter:
            self.particles.SetRot(self.emitter, (-angles[0], angles[1] - 180, 0.0))
        return self.emitter

    def clear(self):
        """Release the emitter; safe to call again after losing the hand or HUD."""
        if self.emitter:
            self.particles.Remove(self.emitter)
            self.emitter = None
