# -*- coding: utf-8 -*-
"""Ray = (origin, unit direction, reach). Origins inside a part are skipped."""
from jin_netease_lib import geometry as placement, space


def ray_box(ray, lower, upper):
    origin, direction, reach = ray
    near, far, normal = 0.0, reach, None
    for axis in (1, 0, 2):
        speed = direction[axis]
        if abs(speed) < 1e-7:
            if not lower[axis] <= origin[axis] <= upper[axis]:
                return None
            continue
        first = (lower[axis] - origin[axis]) / float(speed)
        last = (upper[axis] - origin[axis]) / float(speed)
        enter = min(first, last)
        if enter > near + placement.EPSILON or (normal is None and enter >= 0):
            near = enter
            normal = space.scale(placement.WORLD_AXES[axis], -1 if speed > 0 else 1)
        far = min(far, max(first, last))
        if far + placement.EPSILON < near:
            return None
    if normal is None or near > reach:
        return None
    return space.add(origin, space.scale(direction, near)), normal


def ray_parts(ray, targets):
    """Targets yield (actor, foot, unit quaternion, parts). Return actor, point, normal."""
    origin, direction, reach = ray
    nearest = None
    for actor, foot, rotation, parts in targets:
        local = space.unrotate(space.subtract(origin, foot), rotation)
        aim = space.unrotate(direction, rotation)
        for center, half in parts:
            hit = ray_box((local, aim, reach), space.subtract(center, half), space.add(center, half))
            if hit:
                point, normal = hit
                reach = space.distance_sq(local, point) ** 0.5
                nearest = (actor, space.add(foot, space.rotate(point, rotation)), space.rotate(normal, rotation))
    return nearest
