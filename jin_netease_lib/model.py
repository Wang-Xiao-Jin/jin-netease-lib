# -*- coding: utf-8 -*-
"""Per-simulation settings and hooks. Sizes are full lengths in blocks."""
from math import isinf, isnan

from jin_netease_lib import geometry, space


from jin_netease_lib.settings import Settings


def vector(values, positive=False):
    values = tuple(float(x) for x in values)
    if len(values) != 3 or any(isinf(x) or isnan(x) or (positive and x <= 0) for x in values):
        raise ValueError("Expected three finite components with valid dimensions")
    return values


class Shape(object):
    def __init__(self, size, parts=None, material=(0.8, 0.6, 0.18)):
        self.half = space.scale(vector(size, True), 0.5)
        if parts is None:
            parts = (((0., self.half[1], 0.), self.half),)
        self.parts = tuple((vector(center), vector(half, True)) for center, half in parts)
        if not self.parts:
            raise ValueError("Empty compound shape")
        # Unit-mass diagonal with parallel-axis contributions of each part.
        weights = [h[0] * h[1] * h[2] for c, h in self.parts]
        total = sum(weights)
        self.center = tuple(sum(w * c[k] for w, (c, h) in zip(weights, self.parts)) / total
                            for k in range(3))
        self.inertia = tuple(sum(w * sum(h[j] ** 2 / 3. + (c[j] - self.center[j]) ** 2
                                       for j in range(3) if j != k)
                                 for w, (c, h) in zip(weights, self.parts)) / total for k in range(3))
        self.material = vector(material)
        if min(self.material) < 0 or self.material[2] > 1:
            raise ValueError("Expected nonnegative friction and restitution in [0, 1]")
        self.radius = space.dot(self.half, self.half) ** 0.5

    def boxes(self, foot, rotation):
        return geometry.world_boxes(self.parts, foot, rotation)


class Policy(object):
    """Create one policy per world. Override only the hooks a game needs."""
    def __init__(self, shapes, gravity, ignored=()):
        self.settings = Settings()
        self.exclusions = set()
        self.shapes = dict(shapes)
        self.gravity = float(gravity)
        if self.gravity <= 0 or isnan(self.gravity) or isinf(self.gravity):
            raise ValueError("Supply shapes and a positive gravity magnitude")
        self.ignored = frozenset(ignored)

    def rotation(self, body):
        return body.phys.GetQuaternion()

    def fixed(self, body):
        return body.anchored

    def link(self, world, body):
        return None

    def active(self, body):
        return False

    def propelled(self, body):
        return False

    def fixed_pairs(self, world):
        return ((j.body.actor, j.parent.actor) for j in getattr(world, 'joints', ())
                if j.key is not None and j.parent and j.mode == 'fixed')

    def ignore_actor(self, body):
        return None

    def ignore_pair(self, world, body):
        return ()

    def impact(self, world, body, actor):
        pass

    def terrain_hit(self, world, body):
        pass

    def parked(self, world, body, rotation):
        pass

    def awake(self, world, body):
        pass
