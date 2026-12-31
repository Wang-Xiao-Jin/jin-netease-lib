# -*- coding: utf-8 -*-
"""Local face correction. A scene supplies blocks.GetBlockCollision."""
import heapq

from jin_netease_lib import space
from jin_netease_lib.geometry import Box, WORLD_AXES, EPSILON


class PlacementBox(Box):
    def __init__(self, center, half, axes=WORLD_AXES):
        Box.__init__(self, center, half, axes)
        self.update_bounds()

    def update_bounds(self):
        self.bounds = tuple(self.radius(axis) for axis in WORLD_AXES)
        self.start = space.cell(space.subtract(self.center, self.bounds))
        self.end = space.add(space.cell(space.add(self.center, self.bounds)), (1, 1, 1))

    def overlaps(self, lower, upper):
        if lower == upper:
            return False
        center = space.scale(space.add(lower, upper), 0.5)
        extent = space.scale(space.subtract(upper, lower), 0.5)
        return self.overlaps_box(center, extent, WORLD_AXES)

    def cells(self, margin=0):
        for east in range(self.start[0] - margin, self.end[0] + margin):
            for height in range(self.start[1] - margin, self.end[1] + margin):
                for south in range(self.start[2] - margin, self.end[2] + margin):
                    yield east, height, south


def block_bounds(scene, pos, dimension, cache):
    if pos not in cache:
        cache[pos] = (scene.blocks.GetBlockCollision(pos) if dimension is None
                      else scene.blocks.GetBlockCollision(pos, dimension))
    return cache[pos]


def blocking_block(pose, scene, dimension, cache):
    for pos in pose.cells(1):
        bounds = block_bounds(scene, pos, dimension, cache)
        if not bounds:
            if pose.overlaps(pos, space.add(pos, (1, 1, 1))):
                return pos, None
            continue
        if pose.overlaps(bounds['min'], bounds['max']):
            return pos, bounds
    return None


def on_face(point, normal, bounds):
    if not bounds or bounds['min'] == bounds['max']:
        return False
    for axis, component in enumerate(normal):
        lower, upper = bounds['min'][axis], bounds['max'][axis]
        if abs(component) > 0.99:
            if abs(point[axis] - (upper if component > 0 else lower)) > EPSILON:
                return False
        elif not lower - EPSILON <= point[axis] <= upper + EPSILON:
            return False
    return True

def fit_face(scene, dimension, block, point0, normal, pose, make_pose, accept):
    """Try the original pose first, then nearby translations on its face."""
    point0 = tuple(point0)
    cache = {}
    hit = blocking_block(pose, scene, dimension, cache)
    if hit is None:
        return pose if accept(pose) else None
    face = block_bounds(scene, block, dimension, cache)
    if not on_face(point0, normal, face):
        return None
    tangent = [i for i in range(3) if abs(normal[i]) < 1e-6]
    if len(tangent) != 2:
        return None
    pending = []
    seen = {point0}
    def offer(point, blocker):
        cell, obstacle = blocker
        if not obstacle or cell == block:
            return
        for i in tangent:
            # Offsets always refer to the original aim. Keep the cursor
            # inside the projected span and the anchor on its source face.
            for center in (obstacle['min'][i] - pose.bounds[i], obstacle['max'][i] + pose.bounds[i]):
                if abs(center - point0[i]) > pose.bounds[i] + EPSILON:
                    continue
                value = point0[i] + (center - pose.center[i])
                if not face['min'][i] <= value <= face['max'][i]:
                    continue
                candidate = point[:i] + (value,) + point[i + 1:]
                if candidate not in seen:
                    seen.add(candidate)
                    heapq.heappush(pending, (space.distance_sq(candidate, point0), candidate))

    offer(point0, hit)
    while pending:
        _, point = heapq.heappop(pending)
        shifted = make_pose(point)
        hit = blocking_block(shifted, scene, dimension, cache)
        if hit:
            offer(point, hit)
        elif accept(shifted):
            return shifted
    return None
