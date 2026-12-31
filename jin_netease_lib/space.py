# -*- coding: utf-8 -*-
from math import cos, floor, radians, sin

FACES = ((0, -1, 0), (0, 1, 0), (0, 0, -1), (0, 0, 1), (-1, 0, 0), (1, 0, 0))


def cell(position):
    return tuple(int(floor(value)) for value in position)


def add(position, delta):
    if len(position) != 3:
        return tuple(start + change for start, change in zip(position, delta))
    return position[0] + delta[0], position[1] + delta[1], position[2] + delta[2]


def scale(vector, factor):
    if len(vector) != 3:
        return tuple(value * factor for value in vector)
    return vector[0] * factor, vector[1] * factor, vector[2] * factor


def distance_sq(first, second):
    return sum((left - right) ** 2 for left, right in zip(first, second))


def subtract(first, second):
    if len(first) != 3:
        return tuple(left - right for left, right in zip(first, second))
    return first[0] - second[0], first[1] - second[1], first[2] - second[2]


def dot(first, second):
    return first[0] * second[0] + first[1] * second[1] + first[2] * second[2]


def cross(first, second):
    return (first[1] * second[2] - first[2] * second[1],
            first[2] * second[0] - first[0] * second[2],
            first[0] * second[1] - first[1] * second[0])


def unit(vector, fallback):
    length = dot(vector, vector) ** 0.5
    return scale(vector, 1.0 / length) if length > 1e-6 else fallback


def up_axis(rotation):
    if not rotation:
        return (0.0, 1.0, 0.0)
    roll, pitch, yaw, scalar = rotation
    return (2 * (roll * pitch - yaw * scalar), 1 - 2 * (roll * roll + yaw * yaw),
            2 * (pitch * yaw + roll * scalar))


def rotate(vector, rotation):
    if not rotation:
        return vector
    axis = rotation[:3]
    delta = scale(cross(axis, vector), 2.0)
    return add(vector, add(scale(delta, rotation[3]), cross(axis, delta)))


def unrotate(vector, rotation):
    return rotate(vector, (-rotation[0], -rotation[1], -rotation[2], rotation[3]))


def actor_rotation(angles):
    pitch, yaw = radians(angles[0]) * 0.5, radians(-angles[1]) * 0.5
    return (sin(pitch) * cos(yaw), cos(pitch) * sin(yaw), -sin(pitch) * sin(yaw), cos(pitch) * cos(yaw))
