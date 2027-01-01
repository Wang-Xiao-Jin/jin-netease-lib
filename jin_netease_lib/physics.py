# -*- coding: utf-8 -*-
"""Public physics API. No automatic event subscriptions."""
from math import hypot, sqrt, radians

from jin_netease_lib.model import Shape, Policy, vector, SoftBody, Sphere, Capsule, Convex
from jin_netease_lib import space
from jin_netease_lib.runtime import Physics
from jin_netease_lib.settings import (
    DEFAULTS, Scope, IGNORE, SENSOR, A_ONLY, B_ONLY, BOTH,
    BEGIN, STAY, END, ATTACK, USE, PICK, PLACE)
from jin_netease_lib.picking import ray_parts
from jin_netease_lib.placement import fit_face, blocking_block, on_face
from jin_netease_lib.sweep import cast, Terrain, ray_shape, bounds, moving_cast

NEW, ADOPT = 'new', 'adopt'
Box = Shape



FIXED, ROPE = 'fixed', 'rope'
HINGE, SLIDER, BALL, SPRING = 'hinge', 'slider', 'ball', 'spring'


def _pair(value):
    a, b = value
    return vector((a, b, 0.))[:2]


def _make(backend, parent, actor, hit, mode, slack, axis=(1., 0., 0.), limits=None,
          motor=None, spring=None, breaking=None, anchor=None):
    anchor = vector(anchor) if anchor is not None else hit
    args = (parent or '', actor, anchor, hit)
    axis = vector(axis)
    if not space.dot(axis, axis):
        raise ValueError('Zero axis')
    options = []
    if limits is not None:
        low, high = _pair(limits)
        if mode not in (HINGE, SLIDER) or low >= high:
            raise ValueError('Invalid limits')
        options.append(('SetRevoluteJointLimit' if mode == HINGE else 'SetPrismaticJointLimit', (low, high)))
    if motor is not None:
        speed, maximum = _pair(motor)
        if mode != HINGE or maximum < 0:
            raise ValueError('Expected hinge motor and positive torque limit')
        options.append(('SetRevoluteJointDrive', (speed, maximum)))
    if mode == SPRING:
        stiffness, damping = _pair(spring or (40., 4.))
        if min(stiffness, damping) < 0 or not 0 <= slack < float('inf'):
            raise ValueError('Invalid spring')
        options.append(('SetDistanceJointParams', (slack, slack, stiffness, damping, 14)))
    elif spring is not None:
        raise ValueError('Spring parameters require a spring joint')
    if breaking is not None:
        thresholds = _pair(breaking)
        if any(t < 0 and t != -1 for t in thresholds):
            raise ValueError('Invalid break threshold')
        options.append(('SetJointBreakForce', thresholds))
    if mode in (FIXED, ROPE):
        key = create_joint(backend, parent, actor, anchor, hit, mode, slack)
    elif mode in (HINGE, SLIDER):
        create = backend.CreateRevoluteJoint if mode == HINGE else backend.CreatePrismaticJoint
        key = create(*(args + (axis,)))
    elif mode in (BALL, SPRING):
        key = (backend.CreateSphericalJoint if mode == BALL else backend.CreateDistanceJoint)(*args)
    else:
        raise ValueError('Unknown joint')
    if key is None:
        return None
    try:
        for name, values in options:
            if not getattr(backend, name)(key, *values):
                raise RuntimeError(name + ' failed')
    except Exception:
        backend.DestroyJoint(key)
        raise
    return key


def create_joint(joints, parent, actor, anchor, point, mode=FIXED, slack=0.):
    """A zero id is valid. Only destroy the newly created joint on failure."""
    if mode == FIXED:
        return joints.CreateFixedJoint(parent or '', actor, tuple(anchor), tuple(point))
    if mode != ROPE or not 0. <= slack < float('inf'):
        raise ValueError('Invalid joint mode or slack')
    key = joints.CreateDistanceJoint(parent or '', actor, tuple(anchor), tuple(point))
    if key is not None and not joints.SetDistanceJointParams(key, 0., slack, 0., 0., 2):
        joints.DestroyJoint(key)
        return None
    return key


class DebugLines(object):
    """Pass a line(start, end, tag) client renderer or a snapshot collector."""
    def __init__(self, line):
        self.line = line

    def rounded(self, box):
        from math import sin, cos, pi
        for point in box.points:
            center = space.add(box.center, point)
            for i, a in enumerate(box.axes):
                b = box.axes[i-1]
                last = space.add(center, space.scale(a, box.rounding))
                for j in range(1, 25):
                    theta = j*pi/12.
                    unit = space.add(space.scale(a, cos(theta)), space.scale(b, sin(theta)))
                    now = space.add(center, space.scale(unit, box.rounding))
                    self.line(last, now, 'curve')
                    last = now
        if len(box.points) == 2:
            for i in (0, 2):
                for sign in (-1.,1.):
                    d = space.add(box.center, space.scale(box.axes[i], box.rounding*sign))
                    self.line(space.add(d, box.points[0]), space.add(d, box.points[1]), 'curve')

    @staticmethod
    def svg(lines):
        """Render a captured frame outside the game without file or UI access."""
        colors = dict(box='#5485b8', curve='#3d997c', center='#ebb642', contact='#ef765b', normal='#ee4158')
        def xy(p):
            return ((p[0]-p[2])*.8660254, (p[0]+p[2])*.5 - p[1])
        rows = [(xy(a), xy(b), colors[tag]) for a,b,tag in lines]
        if not rows:
            raise ValueError('Empty frame')
        x,y = zip(*(p for a,b,c in rows for p in (a,b)))
        view = (min(x)-.12, min(y)-.12, max(x)-min(x)+.24, max(y)-min(y)+.24)
        start = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="%f %f %f %f" stroke-width=".008" stroke-linecap="round">' % view
        return start + ''.join('<path d="M%f,%f L%f,%f" stroke="%s"/>' % (a+b+(color,))
                               for a,b,color in rows) + '</svg>'

    def __call__(self, body, boxes, pivot, contacts):
        if pivot is not None:
            for axis in ((.07,0.,0.), (0.,.07,0.), (0.,0.,.07)):
                self.line(space.subtract(pivot, axis), space.add(pivot, axis), 'center')
        for box in boxes:
            if hasattr(box, 'rounding'):
                if box.rounding:
                    self.rounded(box)
                else:
                    for i,j in box.edges:
                        self.line(space.add(box.center, box.points[i]), space.add(box.center, box.points[j]), 'box')
                continue
            arms = [space.scale(a, h) for a, h in zip(box.axes, box.half)]
            for k in range(3):
                for sign in (-1., 1.):
                    edge = space.add(box.center, space.scale(arms[k-1], sign))
                    for side in (-1., 1.):
                        p = space.add(edge, space.scale(arms[k-2], side))
                        self.line(space.subtract(p, arms[k]), space.add(p, arms[k]), 'box')
        for point, normal, strength in contacts:
            self.line(point, space.add(point, space.scale(normal, .25)), 'normal')
            for axis in ((.03,0.,0.), (0.,.03,0.), (0.,0.,.03)):
                self.line(space.subtract(point, axis), space.add(point, axis), 'contact')


def fragments(body, foot, shape):
    """Yield part center, half extent, orientation, mass, velocity, spin."""
    q = body.phys.GetQuaternion()
    v, w = body.phys.GetLinearVelocity(), body.phys.GetAngularVelocity()
    weights = [h[0]*h[1]*h[2] for c, h in shape.parts]
    unit = body.phys.GetMass() / sum(weights)
    for weight, (local, half) in zip(weights, shape.parts):
        arm = space.rotate(space.subtract(local, shape.center), q)
        pos = space.add(foot, space.rotate(local, q))
        yield pos, half, q, unit*weight, space.add(v, space.cross(w, arm)), w


class Joint(object):
    def __init__(self, world, body, parent, hit, block, normal, mode, slack):
        self.world, self.body, self.parent = world, body, parent
        self.hit, self.block, self.normal = vector(hit), block, normal
        self.params, self.broken = {}, False
        self.mode, self.slack, self.key = mode, slack, None
        self.backend = world.factory.CreatePhysx(world.level)

    def supported(self):
        if self.parent is not None:
            return self.world.props.get(self.parent.actor) is self.parent
        bounds = self.world.blocks.GetBlockCollision(self.block, self.body.dimension)
        return None if not bounds else on_face(self.params.get('anchor', self.hit), self.normal, bounds)

    def configure(self, enabled):
        if type(enabled) is not bool or self not in self.world.joints:
            raise ValueError('Invalid joint or switch')
        if enabled == (self.key is not None):
            return self
        body, parent = self.body, self.parent
        if enabled:
            if not self.supported() or self.world.props.get(body.actor) is not body:
                raise ValueError('Invalid support or body')
            if not body.activate(self.world) or (parent and not parent.activate(self.world)):
                raise RuntimeError('Cannot wake attached body')
            actor = parent.actor if parent else None
            key = _make(self.backend, actor, body.actor, self.hit, self.mode, self.slack, **self.params)
            if key is None:
                raise RuntimeError('Joint creation failed')
            self.key = key
            if parent:
                self.world.policy.exclusions.add(frozenset((actor, body.actor)))
            elif self.mode == FIXED:
                body.anchored = True
        else:
            if self.backend.DestroyJoint(self.key) is False and self.backend.GetJointFrames(self.key):
                raise RuntimeError('Joint is still connected')
            self.key = None
            if parent:
                pair = frozenset((parent.actor, body.actor))
                if not any(j.key is not None and j.parent and
                           frozenset((j.body.actor, j.parent.actor)) == pair for j in self.world.joints):
                    self.world.policy.exclusions.discard(pair)
            else:
                body.anchored = any(j.body is body and not j.parent and j.mode == FIXED
                                    and j.key is not None for j in self.world.joints)
            if self.world.props.get(body.actor) is body and not body.anchored:
                body.phys.WakeUp()
        return self


class World(Physics):
    @classmethod
    def from_server(cls, api, gravity, viewpoints=tuple):
        return cls(api.GetEngineCompFactory(), api.GetLevelId(), api.GetMinecraftEnum(),
                   Policy({}, gravity), viewpoints)

    def define(self, kind, shape, layer=None, density=10.):
        if not kind or kind in self.policy.shapes or not isinstance(shape, Shape):
            raise ValueError('Expected a new named shape')
        if not 0 < density < float('inf'):
            raise ValueError('Invalid density')
        self.policy.shapes[kind] = shape
        self.policy.settings.layers[kind] = layer or kind
        self.densities[kind] = density
        return self.kind(kind)

    def attach(self, entity_id, dimension, kind, ownership=NEW):
        if ownership not in (NEW, ADOPT):
            raise ValueError('Unknown ownership mode')
        return self.add(entity_id, kind, dimension, ownership == NEW, self.densities.get(kind, 10.))

    def configure(self, **values):
        return Scope(self.policy.settings, 'world').configure(**values)

    def reset(self, *keys):
        return Scope(self.policy.settings, 'world').reset(*keys)

    def layer(self, name):
        return Scope(self.policy.settings, 'layer', name)

    def kind(self, name):
        if name not in self.policy.shapes:
            raise KeyError(name)
        return Scope(self.policy.settings, 'kind', name)

    def pair(self, a, b, response, events=0):
        self.policy.settings.pair(a, b, response, events)

    def on_contact(self, listener):
        if listener is not None and not callable(listener):
            raise TypeError("Expected a callback or None")
        self.policy.settings.listener = listener

    def raycast(self, ray, dimension, mask=ATTACK | USE | PICK | PLACE):
        nearest = None
        origin, direction, reach = ray
        for body in self.props.values():
            if body.dimension != dimension or not (self.policy.settings.resolve(body)['query_mask'] & mask):
                continue
            foot, q = self.pos(body.actor), self.policy.rotation(body)
            if not foot or not q:
                continue
            shape = self.policy.shapes[body.kind]
            if isinstance(shape, Convex):
                hit = ray_shape((origin, direction, reach), shape.colliders(foot, q)[0])
                candidate = (body.actor,) + hit if hit else None
            else:
                candidate = ray_parts((origin, direction, reach), [(body.actor, foot, q, shape.parts)])
            if candidate:
                nearest = candidate
                reach = space.distance_sq(origin, candidate[1]) ** .5
        return nearest

    def fit_face(self, body, block, point, normal, pose, make_pose, accept):
        config = self.policy.settings.resolve(body)
        if not config['placement_adjust']:
            if blocking_block(pose, self, body.dimension, {}) or not accept(pose):
                return None
            return pose
        return fit_face(self, body.dimension, block, point, normal, pose, make_pose, accept)

    def capabilities(self):
        return DEFAULTS.copy()

    def get_statistics(self):
        return dict(self.policy.settings.stats)

    def _attach(self, body, parent, hit, block, normal, mode, slack, **params):
        if any(self.props.get(b.actor) is not b for b in (body, parent) if b is not None):
            raise ValueError('Foreign joint endpoint')
        if body is parent or (parent and parent.dimension != body.dimension):
            raise ValueError('Invalid joint endpoints')
        joint = Joint(self, body, parent, hit, block, normal, mode, slack)
        joint.params.update(params)
        self.joints.add(joint)
        try:
            return joint.configure(True)
        except Exception:
            self.joints.discard(joint)
            raise

    def attach_to_block(self, body, block, hit, normal, mode=FIXED, slack=0., **params):
        return self._attach(body, None, hit, tuple(block), tuple(normal), mode, slack, **params)

    def connect(self, body, parent, hit, mode=FIXED, slack=0., **params):
        return self._attach(body, parent, hit, None, None, mode, slack, **params)

    def detach_joint(self, joint):
        if joint in self.joints:
            joint.configure(False)
            self.joints.remove(joint)

    def removed(self, actor):
        for joint in tuple(self.joints):
            if joint.body.actor == actor or (joint.parent and joint.parent.actor == actor):
                self.detach_joint(joint)
        return Physics.removed(self, actor)

    def add_soft(self, mesh, dimension, terrain=True):
        if not isinstance(mesh, SoftBody) or mesh in self.meshes:
            raise ValueError('Expected unregistered mesh')
        self.meshes[mesh] = dimension, terrain
        return mesh

    def remove_soft(self, mesh):
        return self.meshes.pop(mesh, None) is not None

    def _soft_step(self, args):
        dim = args['dimensionId']
        terrain = Terrain(self.blocks, dim)

        def collide(p, radius):
            half = (radius,) * 3
            bounds = space.subtract(p, half), space.add(p, half)
            for obstacle in terrain.candidates(bounds, (0., 0., 0.)):
                delta = space.subtract(p, obstacle.center)
                depth = [h + radius - abs(d) for h, d in zip(obstacle.half, delta)]
                k = depth.index(min(depth))
                if depth[k] > 0:
                    point = list(p)
                    point[k] += depth[k] if delta[k] >= 0 else -depth[k]
                    p = tuple(point)
            return p
        for mesh, (dimension, solid) in self.meshes.items():
            if dim == dimension and mesh.enabled:
                mesh.step(args['deltaTime'], (0., -self.policy.gravity, 0.), collide if solid else None)

    def before(self, args):
        if args['deltaTime'] > 0:
            if self.meshes:
                self._soft_step(args)
            for joint in tuple(self.joints):
                if joint.key is not None and joint.body.dimension == args['dimensionId']:
                    if joint.params.get('breaking') is not None:
                        joint.broken = bool(joint.backend.IsJointBroken(joint.key))
                    if joint.broken or joint.supported() is False or not joint.backend.GetJointFrames(joint.key):
                        self.detach_joint(joint)
        Physics.before(self, args)

    before_step = before
    after_step = Physics.after
    remove = removed


class BlastField(object):
    """solid(neighbor_cell, inward_face) must ignore unloaded cells."""

    def __init__(self, origin, power, scale=1., solid=None):
        if not (0 <= power < float('inf') and 0 <= scale < float('inf')):
            raise ValueError('Expected non-negative power and scale')
        self.origin = vector(origin)
        self.scale = scale
        self.range = max(3.5, power * 1.4)
        self.solid = solid
        self._walls = None
        self.rotation = min(2.2, power * .5) * scale
        if power <= 1.2:
            self.radial = .06 * power
            self.lift = .17 * power / .6 if power <= .6 else .17 + .14 * (power - .6) / .6
        elif power <= 3.:
            t = (power - 1.2) / 1.8
            self.radial, self.lift = .072 + .158 * t, .31 + .24 * t
        else:
            self.radial = min(.56, .23 + (power - 3.) * .24)
            self.lift = min(1.2, .55 + (power - 3.) * .57)

    def walls(self):
        if self._walls is None:
            cell = space.cell(self.origin)
            self._walls = sum(1 for face in space.FACES if not face[1] and self.solid
                              and self.solid(space.add(cell, face), space.scale(face, -1)))
        return self._walls

    def impulse(self, center, half, upward=1.):
        x, _, z = space.subtract(center, self.origin)
        factor = self.radial / max(.25, hypot(x, z))
        base = (x * factor, self.lift * upward, z * factor)
        return self.focus(center, half, base, 1.) if upward > 0 else space.scale(base, self.scale)

    def focus(self, center, half, base, response=.5):
        x, y, z = delta = space.subtract(center, self.origin)
        proximity = max(0., 1. - sqrt(space.dot(delta, delta)) / 2.5)
        if not proximity:
            return space.scale(base, self.scale)
        gap = hypot(max(0., abs(x) - half[0]), max(0., abs(z) - half[2]))
        height = max(0., y)
        below = min(1., height * 8.) * height / (max(.125, height) + gap)
        gain = self.scale * (1. + proximity * response * (.1 + .05 * self.walls() + .2 * below))
        lateral = 1. - .85 * proximity * response * below
        vx, vy, vz = base
        lift = sqrt(vy * vy + (vx * vx + vz * vz) * (1. - lateral * lateral))
        return space.scale((vx * lateral, lift, vz * lateral), gain)

    def spin(self, velocity, scale=1.):
        x, _, z = velocity
        speed = hypot(x, z)
        if speed < 1e-6 or not scale:
            return (0., 0., 0.)
        rate = 18. * self.rotation * scale / speed
        return z * rate, 0., -x * rate

    def apply(self, world, dimension, upward=1., spin_scale=0., ticks_per_second=20., accept=None):
        """Return applied actors and any angular write failures separately. One call per event."""
        if not 0 < ticks_per_second < float('inf'):
            raise ValueError('Expected positive tick frequency')
        applied, failed_spin = [], []
        for body in list(world.props.values()):
            if body.dimension != dimension or world.policy.fixed(body) or (accept and not accept(body)):
                continue
            foot, rotation = world.pos(body.actor), world.policy.rotation(body)
            if not foot or not rotation:
                continue
            low, high = bounds(world.policy.shapes[body.kind].colliders(foot, rotation))
            center = space.scale(space.add(low, high), .5)
            half = space.scale(space.subtract(high, low), .5)
            if space.distance_sq(center, self.origin) > self.range ** 2:
                continue
            delta = self.impulse(center, half, upward)
            if not space.dot(delta, delta) or not body.impulse(world, space.scale(delta, ticks_per_second)):
                continue
            applied.append(body.actor)
            if spin_scale:
                spin = space.scale(self.spin(delta, spin_scale), radians(ticks_per_second))
                current = body.phys.GetAngularVelocity()
                if current is None or not body.phys.SetAngularVelocity(space.add(current, spin)):
                    failed_spin.append(body.actor)
        return applied, failed_spin
