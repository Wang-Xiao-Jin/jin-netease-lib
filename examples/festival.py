# -*- coding: utf-8 -*-
"""Host owns entity creation, registration, events and network messages."""
from jin_netease_lib import physics as px
from jin_netease_lib.lighting import Profile


def define_crate(world):
    """Call once, before attaching any entity of this kind."""
    return world.define('demo_crate', px.Box((.6, .8, .6)), layer='prop', density=4.)


def attach_crate(world, actor, dimension):
    """Use NEW only for an actor without an existing PxActor."""
    return world.attach(actor, dimension, 'demo_crate', px.NEW)


def launch(body):
    """Server. Use physical impulse, not a direct change in velocity."""
    return body.apply_impulse_at_center((.5, 2., 0.))


FUSE = Profile(2., .45, .03, .24, 0xff792f, flicker=True)
SHELL = Profile(8., .9, .15, .45, 0xffb057)


def follow(scene, actor, point, eye, seconds):
    """Client. Refresh while burning, stop on removal."""
    key = ('demo_fuse', actor)
    if point is None:
        scene.stop(key)
    else:
        scene.add(FUSE, point, eye, seconds, owner=key)


def burst(scene, point, eye, seconds, color):
    """Client. Add once per authoritative burst, then let the light expire."""
    scene.add(SHELL, point, eye, seconds, color=color)
