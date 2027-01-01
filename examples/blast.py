# -*- coding: utf-8 -*-
"""Call once from an authoritative explosion callback. Does not register listeners."""
from jin_netease_lib import physics as px


def burst(world, dimension, origin, power, solid, allowed):
    field = px.BlastField(origin, power, solid=solid)
    return field.apply(world, dimension, spin_scale=.5, accept=allowed)


def crossing():
    cube = px.Shape((1., 1., 1.))
    q = (0., 0., 0., 1.)
    p, target = (0., 0., 0.), (5., 0., 0.)
    return px.moving_cast(cube.colliders(p, q), cube.colliders(target, q),
                          p, (3., 0., 0.), (0., 0., 0.),
                          target, (-2., 0., 0.))
