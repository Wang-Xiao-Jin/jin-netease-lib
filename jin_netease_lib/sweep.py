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


def _core(box):
    if isinstance(box, placement.HullBox):
        return box.points, box.faces, box.edges, box.rounding
    vertices = []
    for signs in product((-1., 1.), repeat=3):
        p = ZERO
        for a, h, s in zip(box.axes, box.half, signs):
            p = space.add(p, space.scale(a, h*s))
        vertices.append(p)
    edges = [(i,i+k) for i in range(8) for k in (1,2,4) if not i & k]
    return vertices, box.axes, edges, 0.


def _features(source, target, edges, offset):
    for p in source:
        p = space.add(p, offset)
        for v in target:
            yield space.subtract(p, v)
        for a,b in edges:
            arm = space.subtract(p, target[a])
            axis = space.subtract(target[b], target[a])
            length = space.dot(axis, axis)
            if length > 1e-12:
                f = space.dot(arm, axis) / length
                if 0. < f < 1.:
                    yield space.subtract(arm, space.scale(axis, f))


def convex_cast(first, second, travel, skin):
    # Face normals and edge cross products bound the polytope sweep.
    # Refine first contact against rounded vertices and edges at the new time.
    pa, fa, ea, ra = _core(first)
    pb, fb, eb, rb = _core(second)
    offset = space.subtract(first.center, second.center)
    margin = ra + rb
    axes = list(fa) + list(fb) + list(placement.WORLD_AXES)
    for a,b in ea:
        edge = space.subtract(pa[a], pa[b])
        for i,j in eb:
            axes.append(space.cross(edge, space.subtract(pb[i], pb[j])))
    enter, leave = -float('inf'), 1.
    depth, nearest, normal = float('inf'), None, None
    for iteration in range(16):
        previous = max(enter, 0.)
        if margin:
            d = space.add(offset, space.scale(travel, previous))
            axes.extend(_features(pa, pb, eb, d))
            axes.extend(_features(pb, pa, ea, space.scale(d, -1.)))
        for axis in axes:
            length = space.dot(axis, axis)
            if length < 1e-16:
                continue
            n = space.scale(axis, length ** -.5)
            a = [space.dot(p, n) for p in pa]
            b = [space.dot(p, n) for p in pb]
            origin, speed = space.dot(offset, n), space.dot(travel, n)
            left = max(a)-min(b)+margin+origin
            right = max(b)-min(a)+margin-origin
            if min(left, right) < depth:
                depth = min(left, right)
                nearest = n if right < left else space.scale(n, -1.)
            if abs(speed) < TINY:
                if min(left,right)+skin <= TINY:
                    return None
                continue
            start, end = (-left-skin)/speed, (right+skin)/speed
            if speed < 0:
                start, end = end, start
            if start > enter:
                enter, normal = start, n if speed < 0 else space.scale(n, -1.)
            leave = min(leave, end)
            if enter > leave or leave <= 0:
                return None
        if enter < 0:
            return 0., nearest, depth
        if not margin or enter - previous < 1e-9:
            return enter, normal, 0.
        axes = []
    return enter, normal, 0.


def ray_shape(ray, box):
    origin, direction, reach = ray
    point = placement.HullBox(origin, ZERO, placement.WORLD_AXES, (ZERO,), (), (), 0.)
    travel = space.scale(direction, reach)
    hit = convex_cast(point, box, travel, 0.)
    if hit:
        return space.add(origin, space.scale(travel, hit[0])), hit[1]


def cast(first, second, travel, skin=0.0, axes=None, radii=None):
    if isinstance(first, placement.HullBox) or isinstance(second, placement.HullBox):
        return convex_cast(first, second, travel, skin)
    offset = space.subtract(first.center, second.center)
    enter, leave = -float('inf'), 1.0
    nearest, depth = None, float('inf')
    normal = None
    for axis in axes or axes_for(first.axes, second.axes):
        origin = space.dot(offset, axis)
        speed = space.dot(travel, axis)
        radius = radii[axis] if radii else first.radius(axis) + second.radius(axis)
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
    rotation = space.scale(turn, sin(half_angle) / angle if angle else 0.) + (cos(half_angle),)
    origin = space.add(pivot, space.scale(travel, fraction))
    for box in boxes:
        axes = tuple(space.rotate(axis, rotation) for axis in box.axes)
        arm = space.rotate(space.subtract(box.center, pivot), rotation)
        if isinstance(box, placement.HullBox):
            yield box.rotated(space.add(origin, arm), axes, rotation)
        else:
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


def floor_descent(boxes, obstacles, limits, travel, turn):
    """Exact vertical contact on an upright box over a level floor."""
    if (len(boxes) != 1 or travel[1] >= -TINY or travel[0] or travel[2] or turn[0] or turn[2]):
        return None
    box = boxes[0]
    if (isinstance(box, placement.HullBox) or box.axes[1] != placement.UP or
            box.axes[0][1] or box.axes[2][1]):
        return None
    # The uppermost plane must support the projection of the centre.
    # Never use this path for overhangs, side walls or penetration.
    top = -float('inf')
    supported = False
    for obstacle in obstacles:
        height = obstacle.center[1] + obstacle.half[1]
        if height > top:
            top, supported = height, False
        if height == top and not supported:
            supported = (abs(box.center[0]-obstacle.center[0]) < obstacle.half[0]-TINY and
                         abs(box.center[2]-obstacle.center[2]) < obstacle.half[2]-TINY)
    if supported and limits[0][1] >= top:
        fraction = (top-limits[0][1]) / travel[1]
        if fraction < 1. - TINY:
            return fraction, placement.UP, 0.
    return None


class Terrain(object):
    def __init__(self, blocks, dimension):
        self.blocks = blocks
        self.dimension = dimension
        self.cache = {}
        self.fast_sweep = True
        self.flat_clear = False
        self.floor_slop = placement.EPSILON
        self.axes_cache = {}
        self.angular_ccd = True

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
        return spin_limit(boxes, obstacles, pivot, travel, turn, radius * sqrt(space.dot(turn, turn)), self.angular_ccd)

    def contacts(self, boxes, pivot, travel, turn, flight=False, limits=None):
        self.flat_clear = False
        angle = sqrt(space.dot(turn, turn))
        if len(boxes) == 1 and boxes[0].center == pivot:
            radius = sqrt(space.dot(boxes[0].half, boxes[0].half))
        else:
            radius = max(sqrt(sum((abs(space.dot(space.subtract(box.center, pivot), axis)) + half) ** 2
                                  for axis, half in zip(box.axes, box.half))) for box in boxes)
        arc = angle * radius
        limits = limits or bounds(boxes)
        region = rotation_bounds(limits, pivot, turn, radius)
        if flight:
            region = space.add(region[0], (0, -1, 0)), region[1]
        obstacles = tuple(self.candidates(region, travel))
        if not obstacles:
            return [], 1.0
        if self.fast_sweep and not flight:
            floor = floor_descent(boxes, obstacles, limits, travel, turn)
            if floor:
                self.flat_clear = True
                return [floor], 1.
        basis = boxes[0].axes
        if self.fast_sweep:
            # Callers may supply lists for either the frame or its axes.
            if not isinstance(basis, tuple) or any(isinstance(axis, list) for axis in basis):
                basis = tuple(tuple(axis) for axis in basis)
            if basis not in self.axes_cache:
                self.axes_cache[basis] = axes_for(basis, placement.WORLD_AXES)
            axes = self.axes_cache[basis]
        else:
            axes = axes_for(basis, placement.WORLD_AXES)
        hits = []
        limited = travel
        for unused in range(3):
            # A stationary sweep can never close along a separating normal.
            if self.fast_sweep and limited == ZERO:
                break
            hit = _crossing(boxes, obstacles, axes, limited, self.floor_slop)
            if not hit:
                break
            fraction, normal, depth = hit
            hits.append(hit)
            inward = space.dot(limited, normal)
            limited = space.add(limited, space.scale(normal, inward * (fraction - 1.0)))
        if arc < 0.01 or (not flight and any(hit[1][1] > 0.999 for hit in hits)):
            return hits, 1.0
        limit = spin_limit(boxes, obstacles, pivot, limited, turn, arc, self.angular_ccd)
        return hits, limit


def first_crossing(boxes, obstacles, axes, travel):
    hit = _crossing(boxes, obstacles, axes, travel)
    return hit[:2] if hit else None


def _crossing(boxes, obstacles, axes, travel, floor_slop=placement.EPSILON):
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
            # A rolling corner may dip just below a shared floor seam.
            # Keep genuine wall and step contacts above that small tolerance.
            if abs(normal[1]) < 0.5 and box.center[1] - box.radius(placement.UP) >= top - floor_slop:
                continue
            nearest = fraction, normal, max(0.0, depth)
    return nearest


def spin_limit(boxes, obstacles, pivot, travel, turn, arc, adaptive=True):
    if not obstacles:
        return 1.0
    steps = min(24, max(2, int(ceil(arc / 0.04))))
    if adaptive and arc > .04:
        width = min(min(b.half) for b in tuple(boxes) + tuple(obstacles))
        stride = max(.002, min(.04, width * .75))
        steps = min(128, max(steps, int(ceil((arc + sqrt(space.dot(travel, travel))) / stride))))
    for index in range(1, steps + 1):
        fraction = float(index) / steps
        for box in rotated(boxes, pivot, travel, turn, fraction):
            for obstacle in obstacles:
                distance = space.subtract(box.center, obstacle.center)
                if any(abs(distance[axis]) >= obstacle.half[axis] + box.radius(direction)
                       for axis, direction in enumerate(placement.WORLD_AXES)):
                    continue
                if isinstance(box, placement.HullBox):
                    if not cast(box, obstacle, ZERO):
                        continue
                elif not box.overlaps_box(obstacle.center, obstacle.half, obstacle.axes):
                    continue
                return float(index - 1) / steps
    return 1.0


def moving_cast(first, second, pivot, travel, turn, other_pivot, other_travel=ZERO, other_turn=ZERO):
    """Sweep two moving compounds. Rotation vectors are world-axis radians. Return time and normal."""
    first, second = tuple(first), tuple(second)
    if not first or not second:
        return None
    relative = space.subtract(travel, other_travel)
    angle = sqrt(space.dot(turn, turn))
    other_angle = sqrt(space.dot(other_turn, other_turn))

    def reach(parts, origin):
        return max(sqrt(space.distance_sq(p.center, origin)) + sqrt(space.dot(p.half, p.half)) for p in parts)

    arc = angle * reach(first, pivot) + other_angle * reach(second, other_pivot)
    width = max(.002, min(.04, min(min(part.half) for part in first + second) * .5))
    count = max(1, min(512, int(ceil(arc / width))))
    step = space.scale(relative, 1. / count)
    for index in range(count + 1):
        t = float(index) / count
        a = tuple(rotated(first, pivot, relative, turn, t))
        b = tuple(rotated(second, other_pivot, ZERO, other_turn, t))
        nearest = None
        for left in a:
            for right in b:
                hit = cast(left, right, step if index < count else ZERO)
                if hit and (nearest is None or hit[0] < nearest[0]):
                    nearest = hit
        if nearest:
            return (index + nearest[0]) / count, nearest[1]
    return None
