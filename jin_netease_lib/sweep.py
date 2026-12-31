# -*- coding: utf-8 -*-
from itertools import product
from math import ceil, cos, sin, sqrt

from jin_netease_lib import geometry as placement, space

ZERO = (0.0, 0.0, 0.0)
TINY = 1e-8


def axis_box(lower, upper):
    return placement.Box(space.scale(space.add(lower, upper), 0.5), space.scale(space.subtract(upper, lower), 0.5))


def axes_for(first, second):
    if first == second:
        return first
    axes = list(first)
    for source in (second, (space.cross(left, right) for left in first for right in second)):
        for axis in source:
            length = space.dot(axis, axis)
            if length < TINY:
                continue
            unit = space.scale(axis, length ** -0.5)
            if not any(abs(space.dot(unit, previous)) > 1 - TINY for previous in axes):
                axes.append(unit)
    return axes


def cast(first, second, travel, skin=0.0, axes=None):
    offset = space.subtract(first.center, second.center)
    enter, leave = -float('inf'), 1.0
    nearest, depth = None, float('inf')
    normal = None
    for axis in axes or axes_for(first.axes, second.axes):
        origin = space.dot(offset, axis)
        speed = space.dot(travel, axis)
        radius = first.radius(axis) + second.radius(axis)
        overlap = radius - abs(origin)
        if overlap < depth:
            nearest = axis if origin >= 0 else space.scale(axis, -1)
            depth = overlap
        if abs(speed) < TINY:
            if overlap + skin <= TINY:
                return None
            continue
        radius += skin
        start = (-radius - origin) / speed
        end = (radius - origin) / speed
        if start > end:
            start, end = end, start
        if start > enter:
            enter = start
            normal = axis if speed < 0 else space.scale(axis, -1)
        leave = min(leave, end)
        if enter > leave or leave <= 0:
            return None
    if enter < 0:
        return 0.0, nearest, depth
    return enter, normal, 0.0


def rotated(boxes, pivot, travel, turn, fraction):
    angle = sqrt(space.dot(turn, turn))
    half_angle = 0.5 * angle * fraction
    rotation = space.scale(turn, sin(half_angle) / angle) + (cos(half_angle),)
    axes = tuple(space.rotate(axis, rotation) for axis in boxes[0].axes)
    origin = space.add(pivot, space.scale(travel, fraction))
    for box in boxes:
        arm = space.rotate(space.subtract(box.center, pivot), rotation)
        yield placement.Box(space.add(origin, arm), box.half, axes)


def bounds(boxes):
    # A single projection serves both extremes. Never reuse a previous pose.
    lower, upper = [], []
    first = boxes[0]
    for index, axis in enumerate(placement.WORLD_AXES):
        r = first.radius(axis)
        low, high = first.center[index] - r, first.center[index] + r
        for box in boxes[1:]:
            r = box.radius(axis)
            low = min(low, box.center[index] - r)
            high = max(high, box.center[index] + r)
        lower.append(low)
        upper.append(high)
    return tuple(lower), tuple(upper)


def rotation_bounds(limits, pivot, turn, radius):
    lower, upper = limits
    magnitude = space.dot(turn, turn)
    if magnitude < TINY:
        return limits
    extended_low, extended_high = [], []
    for low, high, center, component in zip(lower, upper, pivot, turn):
        reach = radius * sqrt(max(0.0, magnitude - component * component))
        extended_low.append(max(low - reach, center - radius))
        extended_high.append(min(high + reach, center + radius))
    return tuple(extended_low), tuple(extended_high)


class Terrain(object):
    def __init__(self, blocks, dimension):
        self.blocks = blocks
        self.dimension = dimension
        self.cache = {}
        self.fast_sweep = True

    def candidates(self, limits, travel):
        lower, upper = limits
        count = max(1, int(ceil(max(map(abs, travel)))))
        delta = space.scale(travel, 1.0 / count)
        seen = set()
        for index in range(count):
            offset = space.scale(delta, index)
            ranges = []
            for low, high, start, move in zip(lower, upper, offset, delta):
                begin = int((low + start + min(move, 0)) // 1)
                end = int((high + start + max(move, 0)) // 1)
                ranges.append(range(begin, end + 1))
            for cell in product(*ranges):
                if cell in seen:
                    continue
                seen.add(cell)
                if cell not in self.cache:
                    shape = self.blocks.GetBlockCollision(cell, self.dimension)
                    if not shape:
                        obstacle = axis_box(cell, space.add(cell, (1, 1, 1)))
                    elif shape['min'] == shape['max']:
                        obstacle = None
                    else:
                        obstacle = axis_box(shape['min'], shape['max'])
                    self.cache[cell] = obstacle
                obstacle = self.cache[cell]
                if obstacle is not None:
                    yield obstacle

    def clear(self, box, travel):
        axes = axes_for(box.axes, placement.WORLD_AXES)
        for obstacle in self.candidates(bounds((box,)), travel):
            if cast(box, obstacle, travel, axes=axes):
                return False
        return True

    def roll_limit(self, boxes, pivot, travel, turn, radius, floor):
        region = rotation_bounds(bounds(boxes), pivot, turn, radius)
        obstacles = tuple(box for box in self.candidates(region, travel)
                          if box.center[1] + box.half[1] > floor + placement.EPSILON)
        return spin_limit(boxes, obstacles, pivot, travel, turn, radius * sqrt(space.dot(turn, turn)))

    def contacts(self, boxes, pivot, travel, turn, flight=False):
        angle = sqrt(space.dot(turn, turn))
        radius = max(sqrt(sum((abs(space.dot(space.subtract(box.center, pivot), axis)) + half) ** 2
                              for axis, half in zip(box.axes, box.half))) for box in boxes)
        arc = angle * radius
        limits = bounds(boxes)
        region = rotation_bounds(limits, pivot, turn, radius)
        if flight:
            region = space.add(region[0], (0, -1, 0)), region[1]
        obstacles = tuple(self.candidates(region, travel))
        if not obstacles:
            return [], 1.0
        axes = axes_for(boxes[0].axes, placement.WORLD_AXES)
        hits = []
        limited = travel
        for unused in range(3):
            # A stationary sweep can never close along a separating normal.
            if self.fast_sweep and limited == ZERO:
                break
            hit = _crossing(boxes, obstacles, axes, limited)
            if not hit:
                break
            fraction, normal, depth = hit
            hits.append(hit)
            inward = space.dot(limited, normal)
            limited = space.add(limited, space.scale(normal, inward * (fraction - 1.0)))
        if arc < 0.01 or (not flight and any(hit[1][1] > 0.999 for hit in hits)):
            return hits, 1.0
        limit = spin_limit(boxes, obstacles, pivot, limited, turn, arc)
        return hits, limit


def first_crossing(boxes, obstacles, axes, travel):
    hit = _crossing(boxes, obstacles, axes, travel)
    return hit[:2] if hit else None


def _crossing(boxes, obstacles, axes, travel):
    nearest = None
    for obstacle in obstacles:
        top = obstacle.center[1] + obstacle.half[1]
        for box in boxes:
            hit = cast(box, obstacle, travel, axes=axes)
            if not hit:
                continue
            fraction, normal, depth = hit
            if fraction >= 1.0 - TINY or (nearest and fraction >= nearest[0]):
                continue
            closing = -space.dot(travel, normal)
            if closing <= TINY:
                continue
            if abs(normal[1]) < 0.5 and box.center[1] - box.radius(placement.UP) >= top - placement.EPSILON:
                continue
            nearest = fraction, normal, max(0.0, depth)
    return nearest


def spin_limit(boxes, obstacles, pivot, travel, turn, arc):
    if not obstacles:
        return 1.0
    steps = min(24, max(2, int(ceil(arc / 0.04))))
    for index in range(1, steps + 1):
        fraction = float(index) / steps
        for box in rotated(boxes, pivot, travel, turn, fraction):
            for obstacle in obstacles:
                distance = space.subtract(box.center, obstacle.center)
                if any(abs(distance[axis]) >= obstacle.half[axis] + box.radius(direction)
                       for axis, direction in enumerate(placement.WORLD_AXES)):
                    continue
                if not box.overlaps_box(obstacle.center, obstacle.half, obstacle.axes):
                    continue
                return float(index - 1) / steps
    return 1.0
