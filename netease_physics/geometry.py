# -*- coding: utf-8 -*-
from netease_physics import space

UP = (0, 1, 0)
FORWARD = (0, 0, 1)
WORLD_AXES = ((1, 0, 0), UP, FORWARD)
EPSILON = 0.001


def nearest_point(source, center, half, axes):
    offset = space.subtract(source, center)
    point = center
    for axis, extent in zip(axes, half):
        projection = max(-extent, min(extent, space.dot(offset, axis)))
        point = space.add(point, space.scale(axis, projection))
    return point


def quaternion(axes):
    right, up, front = axes
    trace = right[0] + up[1] + front[2]
    if trace > 0:
        factor = 2 * (1 + trace) ** 0.5
        return ((up[2] - front[1]) / factor, (front[0] - right[2]) / factor,
                (right[1] - up[0]) / factor, factor / 4)
    major = max(range(3), key=lambda index: axes[index][index])
    second, third = (major + 1) % 3, (major + 2) % 3
    factor = 2 * (1 + 2 * axes[major][major] - trace) ** 0.5
    result = [0.0] * 4
    result[major] = factor / 4
    result[second] = (axes[major][second] + axes[second][major]) / factor
    result[third] = (axes[major][third] + axes[third][major]) / factor
    result[3] = (axes[second][third] - axes[third][second]) / factor
    return tuple(result)


class Box(object):
    def __init__(self, center, half, axes=WORLD_AXES):
        self.center = center
        self.half = half
        self.axes = axes

    def radius(self, direction):
        return sum(abs(space.dot(axis, direction)) * size for axis, size in zip(self.axes, self.half))

    def overlaps_box(self, center, extent, axes):
        gap = space.subtract(center, self.center)
        for direction in axes + self.axes:
            if self._separate(direction, gap, extent, axes):
                return False
        for axis in self.axes:
            for other in axes:
                direction = space.cross(axis, other)
                if space.dot(direction, direction) > 1e-8 and self._separate(direction, gap, extent, axes):
                    return False
        return True

    def _separate(self, direction, gap, extent, axes):
        projection = sum(abs(space.dot(axis, direction)) * size for axis, size in zip(axes, extent))
        return abs(space.dot(direction, gap)) + 1e-6 >= self.radius(direction) + projection


def entity_bounds(factory, actor):
    foot = factory.CreatePos(actor).GetFootPos()
    size = factory.CreateCollisionBox(actor).GetSize()
    if not foot or not size or min(size) <= 0:
        return None
    radius, height = size[0] * 0.5, size[1]
    return space.add(foot, (-radius, 0, -radius)), space.add(foot, (radius, height, radius))


def world_boxes(parts, foot, rotation):
    axes = tuple(space.rotate(axis, rotation) for axis in WORLD_AXES)
    for center, half in parts:
        yield space.add(foot, space.rotate(center, rotation)), half, axes
