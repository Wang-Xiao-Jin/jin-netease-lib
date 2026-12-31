# -*- coding: utf-8 -*-
"""Binding for server-side, script-controlled box triggers."""
from jin_netease_lib import space
from jin_netease_lib.settings import Scope, DEFAULTS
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
        self.options = DEFAULTS
        self.options_epoch = -1
        self.gravity_disabled = False
        self.owner = None
        self.fractured = False
        self.anchored = False
        self.actor, self.kind, self.dimension = actor, kind, dimension
        self.phys = phys
        self.rest = rest
        self.rest_sample = self.supporter = self.pending_at = None
        self.parked = self.restoring = False
        self.pending_velocity = ZERO

    def _settings(self):
        if self.owner is None or self.owner.props.get(self.actor) is not self:
            raise RuntimeError("Body is not registered")
        return self.owner.policy.settings

    def configure(self, **values):
        Scope(self._settings(), 'body', self).configure(**values)
        return self

    def reset(self, *keys):
        Scope(self._settings(), 'body', self).reset(*keys)
        return self

    def explain(self, name):
        settings = self._settings()
        value = settings.resolve(self)[name]
        source = next((scope for scope, key in reversed(settings.scopes(self))
                       if name in settings.values.get((scope, key), {})), 'default')
        return dict(value=value, source=source, epoch=settings.epoch, pending=bool(settings.queue))

    def apply_impulse(self, impulse, point):
        self._settings()
        mass = self.phys.GetMass()
        if not mass or mass <= 0:
            return False
        return self.impulse(self.owner, space.scale(impulse, 1.0 / mass), point)

    def apply_impulse_at_center(self, impulse):
        return self.apply_impulse(impulse, None)

    def wake_up(self):
        self._settings()
        return self.activate(self.owner) and self.phys.WakeUp() is not False

    def activate(self, world):
        if world.policy.fixed(self):
            return False
        self.rest_sample = None
        if not self.parked:
            return True
        if not self.phys.SetActorFlag(world.enums.PxActorFlag.eDISABLE_GRAVITY, not self.options["gravity_enabled"]):
            return False
        self.rest.forget(self)
        self.phys.WakeUp()
        world.policy.awake(world, self)
        return True

    def impulse(self, world, velocity_change, point=None, contact=False):
        if not self.activate(world):
            return False
        mass = self.phys.GetMass()
        if not mass or mass <= 0:
            return False
        force = space.scale(velocity_change, mass)
        before = self.phys.GetLinearVelocity()
        if point is None or (not contact and not self.options['external_torque']):
            applied = self.phys.AddForce(force, world.enums.PxForceMode.eIMPULSE)
        else:
            shape = world.policy.shapes[self.kind] if self.owner else None
            if shape and shape.custom_inertia:
                rotation = self.phys.GetQuaternion()
                pivot = space.add(world.pos(self.actor), space.rotate(shape.center, rotation))
                torque = space.unrotate(space.cross(space.subtract(point, pivot), velocity_change), rotation)
                delta = space.rotate(tuple(t / i for t, i in zip(torque, shape.inertia)), rotation)
                spin = self.phys.GetAngularVelocity() or ZERO
                if not self.phys.SetAngularVelocity(space.add(spin, delta)):
                    return False
                applied = self.phys.AddForce(force, world.enums.PxForceMode.eIMPULSE)
                if not applied:
                    self.phys.SetAngularVelocity(spin)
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
        self.level = level
        self.joints = set()
        self.meshes = {}
        self.factory = factory
        self.blocks = factory.CreateBlockInfo(level)
        self.game = factory.CreateGame(level)
        self.enums = enums
        self.policy = policy
        self.viewpoints = viewpoints
        self.props = {}
        self.rest = Resting(self, policy)
        self.frames = {}
        self.densities = {}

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
            if hasattr(shape, 'volume') and not phys.SetMass(shape.volume * density):
                raise RuntimeError('Shape mass failed; discard partial actor')
            if shape.custom_center and not phys.SetCMassLocalPose(shape.center):
                raise RuntimeError('Custom center failed; discard partial actor')
            phys.SetMaxAngularVelocity(MAX_SPIN)
        body = self.props[actor] = Body(actor, kind, dimension, phys, self.rest)
        body.owner = self
        return body

    def removed(self, actor):
        """Call when an entity has left the world. Does not delete entities."""
        body = self.props.pop(actor, None)
        if body:
            self.policy.settings.forget(body)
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
