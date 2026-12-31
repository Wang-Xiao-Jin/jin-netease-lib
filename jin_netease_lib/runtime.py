# -*- coding: utf-8 -*-
"""Binding for server-side, script-controlled box triggers."""
from jin_netease_lib import space
from jin_netease_lib.rest import Resting
from jin_netease_lib.step import Frame, MAX_SPIN
from jin_netease_lib.sweep import ZERO


def add_triggers(phys, parts, density=10.0):
    """Configure fresh PxActor only. The host owns cleanup on failure."""
    if not density > 0 or not parts:
        raise ValueError("Expected positive density and at least one part")
    mass = 0.
    weighted = ZERO
    for center, half in parts:
        if not phys.AddBoxTrigger(center, *half):
            return False
        weight = density * 8. * half[0] * half[1] * half[2]
        mass += weight
        weighted = space.add(weighted, space.scale(center, weight))
    return phys.SetMass(mass) and phys.SetCMassLocalPose(space.scale(weighted, 1. / mass))


class Body(object):
    def __init__(self, actor, kind, dimension, phys, rest):
        self.actor, self.kind, self.dimension = actor, kind, dimension
        self.phys = phys
        self.rest = rest
        self.rest_sample = self.supporter = self.pending_at = None
        self.parked = self.restoring = False
        self.pending_velocity = ZERO

    def activate(self, world):
        if world.policy.fixed(self):
            return False
        self.rest_sample = None
        if not self.parked:
            return True
        if not self.phys.SetActorFlag(world.enums.PxActorFlag.eDISABLE_GRAVITY, False):
            return False
        self.rest.forget(self)
        self.phys.WakeUp()
        world.policy.awake(world, self)
        return True

    def impulse(self, world, velocity_change, point=None):
        if not self.activate(world):
            return False
        mass = self.phys.GetMass()
        if not mass or mass <= 0:
            return False
        force = space.scale(velocity_change, mass)
        before = self.phys.GetLinearVelocity()
        if point is None:
            applied = self.phys.AddForce(force, world.enums.PxForceMode.eIMPULSE)
        else:
            applied = self.phys.AddForceAtPos(force, world.enums.PxForceMode.eIMPULSE, tuple(point))
        if applied:
            if before and before == self.phys.GetLinearVelocity():
                self.pending_at = before
                self.pending_velocity = space.add(self.pending_velocity, velocity_change)
        return applied

    def take_pending(self):
        if self.pending_at is None:
            return ZERO
        velocity = self.pending_velocity if self.phys.GetLinearVelocity() == self.pending_at else ZERO
        self.pending_at = None
        self.pending_velocity = ZERO
        return velocity


class Physics(object):
    """Own a registry per level. Call before/after once per dimension and step."""
    def __init__(self, factory, level, enums, policy, viewpoints=tuple):
        self.factory = factory
        self.blocks = factory.CreateBlockInfo(level)
        self.game = factory.CreateGame(level)
        self.enums = enums
        self.policy = policy
        self.viewpoints = viewpoints
        self.props = {}
        self.rest = Resting(self, policy)
        self.frames = {}

    def pos(self, actor):
        return self.factory.CreatePos(actor).GetFootPos()

    def add(self, actor, kind, dimension, initialize=True, density=10.0):
        """Use initialize=False only for an already configured trigger actor."""
        if actor in self.props:
            raise ValueError("Already registered")
        shape = self.policy.shapes[kind]
        phys = self.factory.CreatePhysx(actor)
        if initialize:
            if not phys.CreatePxActor():
                raise RuntimeError("CreatePxActor failed")
            if not add_triggers(phys, shape.parts, density):
                raise RuntimeError("Box trigger setup failed; discard the partial actor")
            phys.SetMaxAngularVelocity(MAX_SPIN)
        body = self.props[actor] = Body(actor, kind, dimension, phys, self.rest)
        return body

    def removed(self, actor):
        """Call when an entity has left the world. Does not delete entities."""
        body = self.props.pop(actor, None)
        if body and body.parked:
            self.rest.forget(body)
            self.rest.unsupported(body)
        return body

    def before(self, args):
        dimension, dt = args['dimensionId'], args['deltaTime']
        if dt <= 0 or not self.props:
            return
        self.rest.begin(dimension)
        frame = self.frames[dimension] = Frame(self, dimension, dt, self.policy, self.rest)
        active = [b for b in self.props.values() if b.dimension == dimension and not self.policy.fixed(b)]
        frame.simulate(active, {})

    def after(self, args):
        frame = self.frames.pop(args['dimensionId'], None)
        if frame:
            frame.finish()
