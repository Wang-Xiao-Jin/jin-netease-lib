# -*- coding: utf-8 -*-
"""Use selectable sensors for resting props, with support and approach checks."""
from itertools import product
from jin_netease_lib.contacts import use_patch
from jin_netease_lib.settings import BOTH, A_ONLY

from jin_netease_lib import geometry as placement, space
from jin_netease_lib.sweep import bounds

CELL = 2
FAR_SQ = 16 ** 2


def cells(lower, upper):
    return product(*(range(int(a // CELL), int(b // CELL) + 1) for a, b in zip(lower, upper)))


def floor_cells(lower, upper):
    # Include slabs, a neighbouring lip and the block directly under a level foot.
    y = lower[1]
    return tuple(product(range(int(lower[0] // 1), int(upper[0] // 1) + 1),
                         range(int((y - 0.04) // 1), int((y + 0.01) // 1) + 1),
                         range(int(lower[2] // 1), int(upper[2] // 1) + 1)))


class Resting(object):
    def __init__(self, world, policy):
        self.policy = policy
        self.world = world
        self.buckets = {}
        self.sequence = 0
        self.viewers = ()
        self.steps = {}

    def begin(self, dimension):
        step = self.steps[dimension] = self.steps.get(dimension, 0) + 1
        if self.buckets and step % 10 == 1:
            self.viewers = self.world.viewpoints()

    def near(self, dimension, position):
        return any(dim == dimension and eye and space.distance_sq(eye, position) <= FAR_SQ
                   for dim, eye in self.viewers)

    def support(self, body):
        return tuple(self.world.blocks.GetBlockCollision(pos, body.dimension) for pos in body.floor_cells)

    def settled(self, body, foot, rotation, base=None, sleeping=False):
        step = self.steps.get(body.dimension, 0)
        last = body.rest_sample
        if not sleeping and (not last or space.distance_sq(last[1], foot) > 0.009 ** 2
                             or abs(sum(a * b for a, b in zip(last[2], rotation))) < 0.99990
                             or last[3] is not base):
            body.rest_sample = step, foot, rotation, base
            return False
        axes = tuple(space.rotate(axis, rotation) for axis in placement.WORLD_AXES)
        if max(abs(axis[1]) for axis in axes) < 0.99998:
            return False
        if not sleeping and step - last[0] < 2:
            return False
        if base is None and self.policy.settings.rule(body, 'block', A_ONLY)[0] != A_ONLY:
            return False
        if base is not None:
            if not base.parked:
                return False
            self.park(body, foot, rotation, base)
            return body.parked
        half = self.policy.shapes[body.kind].half
        center = space.add(foot, space.scale(axes[1], half[1]))
        x, y, z = center
        bottom = y - placement.Box(center, half, axes).radius((0, 1, 0))
        cell = space.cell((x, bottom - 0.02, z))
        floor = self.world.blocks.GetBlockCollision(cell, body.dimension)
        if not floor or floor['min'] == floor['max']:
            return False
        low, high = floor['min'], floor['max']
        if not (-0.04 <= bottom - high[1] <= 0.012 and low[0] <= x <= high[0] and low[2] <= z <= high[2]):
            return False
        body.rest_sample = None
        self.park(body, foot, rotation)
        return body.parked

    def park(self, body, foot, rotation, base=None):
        # A trigger has no floor contacts. If woken by a nearby actor between
        # support checks it would fall through the floor, waking the whole pile.
        gravity = self.world.enums.PxActorFlag.eDISABLE_GRAVITY
        if not body.phys.SetActorFlag(gravity, True):
            return
        shape = self.policy.shapes[body.kind]
        boxes = shape.colliders(foot, rotation)
        low, high = body.envelope = bounds(boxes)
        body.rest_box = placement.Box(space.scale(space.add(low, high), .5),
                                      space.scale(space.subtract(high, low), .5))
        body.floor_cells = floor_cells(low, high)
        body.floor = self.support(body)
        if not body.phys.PutToSleep():
            body.phys.SetActorFlag(gravity, False)
            return
        body.rest_sample = None
        body.parked = True
        body.supporter = base
        body.supporters = ()
        body.support_epoch = self.policy.settings.epoch
        options = self.policy.settings.resolve(body)
        body.patch_enabled = use_patch(options)
        body.park_geometry = (shape, tuple(foot), tuple(rotation), boxes) if options['contact_cache'] else None
        body.origin = foot
        self.policy.parked(self.world, body, rotation)
        body.buckets = tuple((body.dimension, cell) for cell in cells(low, high))
        if not self.buckets:
            self.viewers = self.world.viewpoints()
        for key in body.buckets:
            self.buckets.setdefault(key, set()).add(body)
        self.sequence += 1
        body.next_probe = self.steps.get(body.dimension, 0) + 1 + self.sequence % 5

    def forget(self, body):
        for key in body.buckets:
            group = self.buckets[key]
            group.discard(body)
            if not group:
                del self.buckets[key]
        body.buckets = ()
        body.park_geometry = None
        body.parked = False
        body.supporter = None
        body.supporters = ()

    def sleeping(self, body):
        base = body.supporter
        supports = getattr(body, 'supporters', ()) or ((base,) if base is not None else ())
        if any(not b.parked or self.world.props.get(b.actor) is not b for b in supports):
            return not body.activate(self.world)
        step = self.steps.get(body.dimension, 0)
        # Selection, statistics and another body's overrides need no wake.
        # A ray query may already have updated options_epoch, so track the
        # support decision independently and retry failed wake operations.
        cfg = self.policy.settings
        if body.support_epoch != cfg.epoch:
            if base is None:
                supported = cfg.rule(body, 'block', A_ONLY)[0] == A_ONLY
            else:
                opts = cfg.resolve(body)
                enabled = use_patch(opts)
                supported = (enabled == body.patch_enabled and all(
                    cfg.rule(body, cfg.layer(b), BOTH)[0] in (BOTH, A_ONLY) for b in supports))
            if not supported:
                return not body.activate(self.world)
            body.support_epoch = cfg.epoch
        if step < body.next_probe:
            return True
        body.next_probe = step + (5 if self.near(body.dimension, body.origin) else 15)
        if body.floor == self.support(body):
            if body.phys.IsSleeping():
                return True
            if (body.phys.GetLinearVelocity() == (0, 0, 0) and body.phys.GetAngularVelocity() == (0, 0, 0)
                    and body.phys.PutToSleep()):
                return True
        return not body.activate(self.world)

    def approach(self, dimension, lower, upper, exclude=None, support=None):
        if not self.buckets:
            return
        for cell in cells(lower, upper):
            for other in tuple(self.buckets.get((dimension, cell), ())):
                if other is exclude or other is support:
                    continue
                if exclude is not None and self.policy.settings.rules:
                    cfg = self.policy.settings
                    if cfg.rule(other, cfg.layer(exclude), BOTH)[0] not in (BOTH, A_ONLY):
                        continue
                low, high = other.envelope
                if all(a <= d and b >= c for a, b, c, d in zip(lower, upper, low, high)):
                    other.activate(self.world)

    def changed(self, dimension, point):
        self.approach(dimension, space.add(point, (-0.05,) * 3), space.add(point, (1.05,) * 3))

    def moving(self, body, center, half, travel, arc, support=None):
        if not self.buckets:
            return
        # Expanding every axis by the diagonal wakes unrelated bodies
        # even when motion is negligible. Use the projected half sizes.
        margin = arc + 0.02
        lower = tuple(p - h - margin + min(0, d) for p, h, d in zip(center, half, travel))
        upper = tuple(p + h + margin + max(0, d) for p, h, d in zip(center, half, travel))
        self.approach(body.dimension, lower, upper, body, support)

    def unsupported(self, body):
        # If a lower prop leaves, the next one can start falling immediately.
        low, high = body.envelope
        self.approach(body.dimension, (low[0], high[1] - 0.04, low[2]),
                      (high[0], high[1] + 0.04, high[2]), body)
