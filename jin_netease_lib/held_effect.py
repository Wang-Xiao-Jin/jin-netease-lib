# -*- coding: utf-8 -*-
"""Per-hand effect routing for Python 2.7. The host owns time, visibility and events."""
from math import sqrt

from jin_netease_lib import space
from jin_netease_lib.held_particle import HeldParticle

AUTO, GPU, ADAPTIVE, BOUND, DYNAMIC, MANUAL, PROJECTED, LOCATOR, OFF = (
    'auto', 'gpu', 'adaptive', 'bound', 'dynamic', 'manual', 'projected', 'locator', 'off')
MODES = (AUTO, GPU, ADAPTIVE, BOUND, DYNAMIC, MANUAL, PROJECTED, LOCATOR, OFF)
# A locator may resolve to the actor origin. Only enable it on explicit request.
DEFAULT_ORDER = (GPU, ADAPTIVE, BOUND, PROJECTED, DYNAMIC)


class Flight(object):
    """The effect must multiply both billboard size and displacement by 1 + variable."""

    def __init__(self, variable, eye_y, hand_scale, factor=16., threshold=.32, warmup=.08, hold=.12):
        if not variable or factor <= 1 or hand_scale <= 0 or not 0 <= warmup <= threshold or hold < 0:
            raise ValueError('Invalid flight calibration')
        self.variable, self.eye_y, self.hand_scale = variable, eye_y, hand_scale
        self.factor, self.threshold, self.warmup, self.hold = float(factor), threshold, warmup, hold

    def offset(self, matrix, local, camera, trace):
        """Return a SetPos offset only if the distant hand ray is clear."""
        if not matrix or len(matrix) != 4 or trace is None:
            return None
        rows = matrix[:3]
        basis = space.dot(rows[0], rows[0])
        if basis < 1e-6:
            return None
        ray = (matrix[3][0] / 16., matrix[3][1] / 16. - self.eye_y, matrix[3][2] / 16.)
        for row, amount in zip(rows, local):
            ray = space.add(ray, space.scale(row[:3], amount))
        eye, forward = camera.GetPosition(), camera.GetForward()
        if not eye or not forward or ray[2] <= .01:
            return None
        right = space.unit(space.cross(forward, (0, 1, 0)), (-1, 0, 0))
        down = space.cross(forward, right)
        direction = space.add(space.scale(right, ray[0]), space.scale(down, ray[1]))
        direction = space.add(direction, space.scale(forward, ray[2]))
        distance = sqrt(space.dot(direction, direction)) * self.hand_scale * self.factor
        if trace(eye, space.unit(direction, forward), int(distance) + 2):
            return None
        shift = tuple(space.dot(row, ray) * (self.factor - 1) / basis for row in rows)
        return space.add(local, shift)


def axes(xyz):
    """CreateBindEntityNew and SetPos use opposite signs for Y and Z."""
    return (xyz[0], -xyz[1], -xyz[2])


class Effect(object):
    """Reusable configuration. Queries and the native effects must be installed by the host."""

    def __init__(self, effect, offset, rotation=(0, 0, 0), bone='rightitem', gpu=None,
                 locator=None, flight=None, dynamic=None, manual=None, projection=None,
                 projected_effect=None, order=DEFAULT_ORDER):
        if not effect or not bone or len(offset) != 3 or len(rotation) != 3 or (gpu and gpu == locator):
            raise ValueError('Invalid hand binding')
        self.order = tuple(order)
        if not self.order or any(mode not in DEFAULT_ORDER for mode in self.order):
            raise ValueError('Only safe fallback modes belong in order')
        self.effect, self.offset, self.rotation, self.bone = effect, tuple(offset), tuple(rotation), bone
        self.gpu, self.locator, self.flight = gpu, locator, flight
        self.dynamic, self.manual, self.projection = dynamic, manual, projection
        self.projected_effect = projected_effect or effect

    def choices(self, requested, gpu_ready):
        if requested not in MODES:
            raise ValueError('Unknown hand particle mode: %s' % requested)
        if requested == OFF:
            return ()
        available = {GPU: self.gpu and gpu_ready, LOCATOR: self.locator, ADAPTIVE: self.flight,
                     BOUND: True, MANUAL: self.manual, DYNAMIC: self.dynamic, PROJECTED: self.projection}
        first = () if requested == AUTO else (requested,)
        return tuple(mode for mode in first + tuple(m for m in self.order if m != requested)
                     if available.get(mode))


class HandEmitter(object):
    """Create one instance per active hand/anchor. Select on equip, tick, draw and clear."""

    def __init__(self, spec, particles, factory, player, camera, trace=None):
        self.spec, self.particles, self.player = spec, particles, player
        self.factory, self.camera, self.trace = factory, camera, trace
        self.query = factory.CreateQueryVariable(player)
        self.active = OFF
        self.emitter = self.far = self.projector = None
        self.distant = False
        self.until = 0.
        self._choices = ()
        self._index = 0

    def _switch(self, index):
        self._release()
        self._index = index
        while self._index < len(self._choices):
            mode = self._choices[self._index]
            key = {GPU: self.spec.gpu, LOCATOR: self.spec.locator}.get(mode)
            if key and self.query.Set(key, 1.) is False:
                self._index += 1
                continue
            self.active = mode
            return

    def select(self, requested=AUTO, gpu_ready=False):
        choices = self.spec.choices(requested, gpu_ready)
        self.clear()
        self._choices = choices
        self._switch(0)
        return self.active

    def _near(self):
        if self.distant and self.emitter:
            self.particles.Show(self.emitter)
        if self.far:
            self.particles.Remove(self.far)
        self.distant, self.far = False, None

    def _release(self):
        key = {GPU: self.spec.gpu, LOCATOR: self.spec.locator}.get(self.active)
        if key:
            self.query.Set(key, 0.)
        if self.projector:
            self.projector.clear()
        elif self.emitter:
            self.particles.Remove(self.emitter)
        self.emitter = self.projector = None
        self._near()
        self.until, self.active = 0., OFF

    def clear(self):
        self._release()
        self._choices, self._index = (), 0

    def tick(self):
        if self.emitter and not self.particles.Exist(self.emitter):
            if self.projector:
                self.projector.emitter = None
            self.emitter = None
            self._near()
        elif self.far and not self.particles.Exist(self.far):
            self.far = None
            self._near()

    def draw(self, now):
        spec, particles = self.spec, self.particles
        while self.active not in (OFF, GPU, LOCATOR):
            if self.active == PROJECTED:
                if not self.projector:
                    self.projector = HeldParticle(particles, spec.projected_effect,
                                                  *(tuple(spec.projection) + (spec.bone,)))
                self.emitter = self.projector.update(self.factory.CreateActorRender(self.player), self.camera)
            elif not self.emitter:
                effect = {DYNAMIC: spec.dynamic, MANUAL: spec.manual}.get(self.active, spec.effect)
                self.emitter = particles.CreateBindEntityNew(
                    effect, self.player, spec.bone, spec.offset, spec.rotation) or None
            if self.emitter:
                if self.active == ADAPTIVE:
                    self._flight(now)
                elif self.active == MANUAL:
                    particles.EmitManually(self.emitter)
                break
            # Adaptive and bound share the same initial native call.
            index = self._index + 1
            if self.active in (ADAPTIVE, BOUND) and self._choices[index:index+1] in ((BOUND,), (ADAPTIVE,)):
                index += 1
            self._switch(index)
        if self.active == OFF and self._choices:
            self._switch(0)  # Retry transient creation failures on the next frame.
        return self.active

    def _flight(self, now):
        spec, flight, particles = self.spec, self.spec.flight, self.particles
        motion = self.factory.CreateActorMotion(self.player).GetMotion()
        speed_sq = space.dot(motion, motion) if isinstance(motion, (list, tuple)) else 0.
        if speed_sq > flight.threshold ** 2:
            self.until = now + flight.hold
        flying = now < self.until
        offset = None
        if flying or (not self.far and speed_sq > flight.warmup ** 2):
            swing = self.query.EvalMolangExpression('variable.attack_time')
            if swing and swing.get('value') == 0:
                pose = self.factory.CreateActorRender(self.player).GetQueryableBoneOrientation(spec.bone)
                offset = flight.offset(pose, axes(spec.offset), self.camera, self.trace)
        if offset and not self.far:
            self.far = particles.CreateBindEntityNew(
                spec.effect, self.player, spec.bone, axes(offset), spec.rotation)
            if self.far:
                particles.Hide(self.far)
                if not particles.SetVariable(self.far, flight.variable, flight.factor - 1):
                    self._near()
        show = bool(flying and offset and self.far and particles.SetPos(self.far, offset))
        if show != self.distant:
            if show:
                particles.Hide(self.emitter)
                particles.Show(self.far)
            else:
                particles.Show(self.emitter)
                if self.far:
                    particles.Hide(self.far)
            self.distant = show
