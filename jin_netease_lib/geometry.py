# -*- coding: utf-8 -*-
from jin_netease_lib import space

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
        a, b, c = self.axes
        u, v, w = self.half
        if self.axes is WORLD_AXES:
            return abs(direction[0])*u + abs(direction[1])*v + abs(direction[2])*w
        x, y, z = direction
        return (abs(a[0]*x + a[1]*y + a[2]*z)*u
                + abs(b[0]*x + b[1]*y + b[2]*z)*v
                + abs(c[0]*x + c[1]*y + c[2]*z)*w)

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


class HullBox(Box):
    """World space convex core plus a spherical margin."""
    def __init__(self, center, half, axes, points, faces, edges, rounding):
        Box.__init__(self, center, half, axes)
        self.points, self.faces, self.edges = points, faces, edges
        self.rounding = rounding

    def rotated(self, origin, axes, rotation):
        return HullBox(origin, self.half, axes, tuple(space.rotate(p, rotation) for p in self.points),
                       tuple(space.rotate(n, rotation) for n in self.faces), self.edges, self.rounding)

    def radius(self, direction):
        return max(abs(space.dot(p, direction)) for p in self.points) + self.rounding

    def support(self, normal):
        values = [space.dot(p, normal) for p in self.points]
        best = max(values)
        points = [p for p, d in zip(self.points, values) if best - d < 1e-7]
        patch = tuple(sum(row)/len(row) for row in zip(*points))
        return space.add(self.center, space.add(patch, space.scale(normal, self.rounding)))


def hull_topology(points):
    from itertools import combinations
    faces = []
    edges = set()
    for i, j, k in combinations(range(len(points)), 3):
        n = space.cross(space.subtract(points[j], points[i]), space.subtract(points[k], points[i]))
        if space.dot(n, n) < 1e-14:
            continue
        n = space.unit(n, UP)
        dots = [space.dot(space.subtract(p, points[i]), n) for p in points]
        if min(dots) < -1e-7 and max(dots) > 1e-7:
            continue
        if min(dots) >= -1e-7:
            n = space.scale(n, -1)
        if not any(space.dot(n, f) > 1.-1e-9 for f in faces):
            faces.append(n)
        edges.update(((i,j),(j,k),(i,k)))
    if len(faces) < 4 or not any(abs(space.dot(n, space.cross(a, b))) > 1e-7
                                 for n, a, b in combinations(faces, 3)):
        raise ValueError('Convex hull needs three-dimensional vertices')
    return tuple(faces), tuple(sorted(edges))
