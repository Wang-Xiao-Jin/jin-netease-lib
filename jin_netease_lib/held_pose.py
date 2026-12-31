# -*- coding: utf-8 -*-
"""Right-hand grip transforms for the NetEase vanilla first-person arm."""
from collections import namedtuple
from math import asin, atan2, cos, degrees, radians, sin

Grip = namedtuple('Grip', 'wrist yaw pitch arm_scale item_scale origin')
BASIS = ((1, 0, 0), (0, 1, 0), (0, 0, 1))


def rotate(point, yaw, pitch, roll):
    # Java PoseStack post-multiplies Y, X, Z.
    x, y, z = point
    a, b, c = map(radians, (yaw, pitch, roll))
    x, y = x * cos(c) - y * sin(c), x * sin(c) + y * cos(c)
    y, z = y * cos(b) - z * sin(b), y * sin(b) + z * cos(b)
    return x * cos(a) + z * sin(a), y, z * cos(a) - x * sin(a)


def camera(point):
    x, y, z = point
    return x, y, -z


def angles(columns):
    x, y, z = columns
    # Bedrock model-space rotation is Rz(z) Ry(-y) Rx(-x).
    return [degrees(v) for v in (-atan2(y[2], z[2]), asin(max(-1, min(1, x[2]))), atan2(x[1], x[0]))]


def arm_axes(grip):
    yaw, pitch = grip.yaw, grip.pitch
    return [rotate((-x, -y, -z), yaw, pitch, 0) for x, y, z in BASIS]


def held(grip):
    wrist, scale, size, origin = grip.wrist, grip.arm_scale, grip.item_scale, grip.origin
    # The bound item inherits the arm's orientation and scale. Its origin is 24 units
    # below rightItem, whose pivot is 1.5 units above Java's palm center.
    axes = arm_axes(grip)

    def project(v):
        return [sum(a*b for a, b in zip(axis, v)) for axis in axes]

    delta = project([p-w for p, w in zip(origin, wrist)])
    return {'position': [round(base + 16 * d / scale, 5) for d, base in zip(delta, (0, 22.5, 0))],
            'rotation': [round(v, 5) for v in angles([project(camera(axis)) for axis in BASIS])],
            'scale': [round(v / scale, 6) for v in size]}


def arm(grip, origin, rotation):
    wrist, scale = grip.wrist, grip.arm_scale
    axes = [camera(rotate(axis, *rotation)) for axis in arm_axes(grip)]
    target = camera([a+b for a, b in zip(origin, rotate(wrist, *rotation))])
    # Vanilla first_person.empty_hand already positions the shoulder at (8.5, 12, 12).
    # Apply only the delta, preserving the engine's swing, walk and equip animations.
    position = [16 * target[i] + scale * (axes[0][i] + 8.5 * axes[1][i]) - base
                for i, base in enumerate((8.5, -12, 12))]
    rotation = [(a-b+180) % 360 - 180 for a, b in zip(angles(axes), (95, -45, 115))]
    return [round(x, 5) for x in position], [round(x, 5) for x in rotation]


def locator_offset(grip, tip, pivot):
    """Map a grip-relative tip after the host's axis conversion into player matrix space."""
    slot = held(grip)
    local = [(value - base) * scale for value, base, scale in zip(tip, pivot, slot['scale'])]
    return tuple(round(sign * (shift - base + sum(x * y for x, y in zip(local, axis))), 5)
                 for axis, shift, base, sign in zip(arm_axes(grip), slot['position'], (0, 24, 0), (1, -1, 1)))
