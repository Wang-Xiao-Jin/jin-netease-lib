# -*- coding: utf-8 -*-
"""Axis-aligned crate against the +X face. Supply a scene and entity filter."""
from jin_netease_lib import space
from jin_netease_lib.placement import PlacementBox, fit_face


def fit_crate(scene, dimension, cell, hit, accept):
    # hit is the original point on the clicked face. accept checks nearby entities.
    normal = (1., 0., 0.)
    half = (.3, .4, .3)

    def make_pose(point):
        center = space.add(point, (half[0] + .001, 0., 0.))
        box = PlacementBox(center, half)
        box.anchor = point
        return box

    return fit_face(scene, dimension, cell, hit, normal, make_pose(hit), make_pose, accept)
