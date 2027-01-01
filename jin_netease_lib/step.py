# -*- coding: utf-8 -*-
from math import sqrt
from itertools import product
from jin_netease_lib.settings import A_ONLY
from jin_netease_lib.model import field_delta

from jin_netease_lib import geometry as placement, space
from jin_netease_lib.contacts import Neighbors
from jin_netease_lib.sweep import Terrain, ZERO, rotated

MAX_SPIN = 24.0
REST_SPEED = 1.8


def slide(velocity, normal, pressure, friction, separating=(), static=0.):
    tangent = space.subtract(velocity, space.scale(normal, space.dot(velocity, normal)))
    length = sqrt(space.dot(tangent, tangent))
    if length < 1e-8:
        return velocity
    braking = 1.0 if length <= static * pressure else min(1.0, friction * pressure / length)
    for direction, limit in separating:
        outward = space.dot(tangent, direction)
        if outward > 0:
            braking = min(braking, max(0., 1. - limit / outward))
    return space.subtract(velocity, space.scale(tangent, braking))


def rolling_spin(spin, velocity, speed_loss, radius):
    """Couple floor braking to rotation around the transverse axis."""
    tangent = velocity[0], 0., velocity[2]
    speed = sqrt(space.dot(tangent, tangent))
    if speed < .35 or speed_loss <= 0. or radius <= 1e-6:
        return spin
    axis = space.scale(space.cross(placement.UP, tangent), 1. / speed)
    along = space.dot(spin, axis)
    # Only the tangential impulse can drive rolling. The circumscribed
    # radius bounds inertia and keeps the contact speed below travel speed.
    remaining = MAX_SPIN**2 - max(0., space.dot(spin, spin) - along*along)
    target = min(speed / radius, sqrt(max(0., remaining)))
    gain = min(target - along, speed_loss / radius)
    return space.add(spin, space.scale(axis, gain)) if gain > 0. else spin


def fixed_groups(edges):
    graph = {}
    for a, b in edges:
        graph.setdefault(a, set()).add(b)
        graph.setdefault(b, set()).add(a)
    while graph:
        todo = [next(iter(graph))]
        group = []
        while todo:
            key = todo.pop()
            if key in graph:
                group.append(key)
                todo.extend(graph.pop(key))
        yield group


def floor_points(terrain, boxes):
    # Preserve gaps at ledges. Only real floor under a corner can carry it.
    for box in boxes:
        low = box.center[1] - box.radius(placement.UP)
        for signs in product((-1., 1.), repeat=3):
            point = box.center
            for axis, extent, sign in zip(box.axes, box.half, signs):
                point = space.add(point, space.scale(axis, extent * sign))
            if point[1] > low + .12:
                continue
            start = space.add(point, (0., -.09, 0.))
            for floor in terrain.candidates((start, space.add(point, (0., .18, 0.))), ZERO):
                gap = point[1] - floor.center[1] - floor.half[1]
                if (-.18 <= gap <= .09 and
                        all(abs(point[k] - floor.center[k]) <= floor.half[k] for k in (0, 2))):
                    yield point, gap


def support_motion(points, center, inertia, velocity, wx, wz, step):
    # Solve non-negative corner impulses on the assembly. Allow a free
    # edge to tip. The three unknowns are vertical speed, pitch and roll.
    rows = []
    for point, gap in points:
        x, z = point[0] - center[0], point[2] - center[2]
        target = (placement.EPSILON - gap) / step
        rows.append((-z, x, min(.45, target), 1. / (1. + (x*x + z*z) / inertia)))
    impulses = [0.] * len(rows)
    for unused in range(12):
        for i, (a, b, target, weight) in enumerate(rows):
            impulse = max(-impulses[i], (target - velocity - a*wx - b*wz) * weight)
            impulses[i] += impulse
            velocity += impulse
            wx += impulse * a / inertia
            wz += impulse * b / inertia
    return velocity, wx, wz


class Frame(object):
    def __init__(self, world, dimension, step, policy, rest=None):
        self.policy = policy
        self.dimension = dimension
        self.settings = policy.settings
        if step > 0:
            self.settings.flush()
            self.settings.step += 1
        self.stats = self.settings.stats if self.settings.enabled() else None
        self.rest = rest
        self.world = world
        self.step = step
        self.gravity = (0, -self.policy.gravity * step, 0)
        self.terrain = Terrain(world.blocks, dimension)
        self.neighbors = Neighbors(world, dimension, step, policy)
        self.impacts = {}
        self.coupled = {}
        self.grouped = set()

    def simulate(self, bodies, throws):
        if self.step <= 0:
            return
        # Solve lower supports first, irrespective of entity insertion order.
        # Parked props already provide a static contact without a pose read.
        active = []
        parked = []
        if self.stats is not None:
            self.stats.update(steps=self.stats.get('steps', 0) + 1, active=0, parked=0)
        for body in bodies:
            if body.parked:
                parked.append(body)
                continue
            foot = self.world.pos(body.actor)
            release = throws.get(body.actor)
            rotation = release.rotation if release and not release.launched else body.phys.GetQuaternion()
            if foot and rotation:
                height = foot[1] + space.up_axis(rotation)[1] * self.policy.shapes[body.kind].half[1]
                active.append((height, body, foot, rotation))
        if self.stats is not None:
            self.stats.update(active=len(active), parked=len(parked))
        # Include fast movers whose old cells miss each other's path.
        if len(active) > 1:
            for height, body, foot, rotation in active:
                if self.settings.resolve(body)['relative_ccd']:
                    velocity = body.phys.GetLinearVelocity() or ZERO
                    if max(map(abs, velocity)) * self.step > 1.:
                        self.neighbors.fast.add(body.actor)
        groups = list(fixed_groups(self.policy.fixed_pairs(self.world)))
        self.grouped = set(key for group in groups for key in group)
        for height, body, foot, rotation in sorted(active, key=lambda item: item[0]):
            self.advance(body, throws, foot, rotation)
        # A hit re-enables gravity immediately. Process the parked set last
        # so newly awake bodies get their floor constraint in this same step.
        for body in parked:
            self.advance(body, throws)
        for group in groups:
            self.support_group(group)

    def support_group(self, group):
        if not all(key in self.coupled for key in group):
            return
        members = [self.coupled[key] for key in group]
        points = []
        mass = 0.
        moment = momentum = ZERO
        vertical = 0.
        for body, boxes, pivot, speed, spin in members:
            weight = body.phys.GetMass()
            if not weight or weight <= 0:
                return
            mass += weight
            moment = space.add(moment, space.scale(pivot, weight))
            momentum = space.add(momentum, space.scale(spin, weight))
            vertical += speed[1] * weight
            points.extend(floor_points(self.terrain, boxes))
        if not points:
            return
        center = space.scale(moment, 1. / mass)
        spin = space.scale(momentum, .94 / mass)
        inertia = sum(body.phys.GetMass() * (self.policy.shapes[body.kind].radius ** 2 / 3.
                      + space.distance_sq(pivot, center)) for body, boxes, pivot, v, s in members) / mass
        vy, wx, wz = support_motion(points, center, inertia, vertical / mass, spin[0], spin[2], self.step)
        for body, boxes, pivot, speed, spin in members:
            phys = body.phys
            linear = phys.GetLinearVelocity()
            angular = phys.GetAngularVelocity()
            up = vy + wz * (pivot[0] - center[0]) - wx * (pivot[2] - center[2])
            phys.SetLinearVelocity((linear[0], up - self.gravity[1], linear[2]))
            phys.SetAngularVelocity((wx, angular[1], wz))
            self.impacts[body] = [hit for hit in self.impacts.get(body, ()) if hit[0][1] < .999]

    def advance(self, body, throws, foot=None, rotation=None):
        # A paused PhysX update cannot consume a queued blast or launch.
        if self.step <= 0:
            return
        actor, phys = body.actor, body.phys
        options = self.settings.resolve(body)
        fields = options['air_drag'] or options['water_drag'] or options['buoyancy']
        disabled = not options['gravity_enabled']
        if disabled != body.gravity_disabled or (body.parked and (fields or not options['sleep'])):
            if not body.activate(self.world):
                return
            if disabled != body.gravity_disabled:
                if not phys.SetActorFlag(self.world.enums.PxActorFlag.eDISABLE_GRAVITY, disabled):
                    raise RuntimeError("SetActorFlag failed")
                body.gravity_disabled = disabled
        if not options['sleep'] and phys.IsSleeping():
            phys.WakeUp()
        release = throws.get(actor)
        if body.parked and not release and body.rest.sleeping(body):
            if not self.neighbors.approaching(body, body.rest_box) or not body.activate(self.world):
                return
        launch = release and not release.launched
        pending = body.take_pending()
        link = self.policy.link(self.world, body)
        host = link.host if link else None
        sleeping = not release and pending == ZERO and phys.IsSleeping()
        foot = foot or self.world.pos(actor)
        rotation = rotation or (release.rotation if launch else phys.GetQuaternion())
        if not foot or not rotation:
            return
        if sleeping and not fields and options['sleep'] and not self.policy.active(body) and not link:
            if body.rest is None:
                return
            if not body.restoring and body.rest.settled(body, foot, rotation, sleeping=True):
                return
            phys.WakeUp()
        velocity = release.velocity if launch else ZERO if sleeping else phys.GetLinearVelocity()
        if not velocity:
            return
        change = pending if disabled else space.add(pending, self.gravity)
        forecast = space.add(velocity, change)
        spin = release.spin if launch else ZERO if sleeping else phys.GetAngularVelocity() or ZERO
        radius = self.policy.shapes[body.kind].radius
        shape = self.policy.shapes[body.kind]
        pivot = space.add(foot, space.rotate(shape.center, rotation)) if shape.custom_center else space.add(
            foot, space.scale(space.up_axis(rotation), shape.half[1]))
        boxes = self.neighbors.colliders(body, foot, rotation)
        if fields:
            sample = self.policy.medium(body, pivot) if self.policy.medium else {}
            forecast = space.add(forecast, field_delta(shape, phys.GetMass(), boxes, velocity,
                                                       options, sample or {}, self.policy.gravity, self.step))
        if options['debug_draw'] and self.policy.debug_draw:
            self.policy.debug_draw(body, boxes, pivot, ())
        box = boxes[0] if len(boxes) == 1 else placement.Box(
            pivot, self.policy.shapes[body.kind].half, boxes[0].axes)
        ignored = release.thrower if release and release.inside_thrower(self.world, body, box) else None
        self.neighbors.spins[actor] = spin
        response = self.neighbors.push(body, box, forecast, host or ignored, boxes)
        moving, support = self.neighbors.transfer(body, box, boxes, response)
        base = support[1] if support else None
        arm, bases = self.neighbors.bearings.get(actor, (ZERO, ()))
        if (self.rest is not None and self.rest.buckets
                and (pending != ZERO or space.dot(velocity, velocity) > 0.01 ** 2
                     or space.dot(spin, spin) > 0.01 ** 2)):
            half = tuple(box.radius(axis) for axis in placement.WORLD_AXES)
            arc = min(radius * 2, sqrt(space.dot(spin, spin)) * radius * self.step)
            self.rest.moving(body, pivot, half, space.scale(forecast, self.step), arc, base)
        curved = isinstance(boxes[0], placement.HullBox)
        if (arm == ZERO and all(b.parked for b in bases)
                and not fields and not curved and actor not in self.grouped and options['sleep']
                and not release and not link and not self.policy.active(body) and body.rest is not None
                and not body.restoring and pending == ZERO and moving == forecast
                and space.dot(velocity, velocity) < 0.32 ** 2 and space.dot(spin, spin) < 0.65 ** 2):
            if body.rest.settled(body, foot, rotation, base):
                if len(bases) > 1:
                    body.supporters = bases
                return
        else:
            body.rest_sample = None
        incoming_spin = self.neighbors.spins.pop(actor, spin)
        if (not fields and not curved and actor in self.grouped and options['joint_support'] and not release and not host
                and options['gravity_enabled'] and not self.policy.active(body)
                and not any(options['lock_translation']) and not any(options['lock_rotation'])
                and pending == ZERO and not support and moving == forecast and spin == incoming_spin
                and self.settings.rule(body, 'block', A_ONLY)[0] == A_ONLY
                and space.dot(velocity, velocity) < .8 ** 2 and space.dot(spin, spin) < 1.6 ** 2):
            self.coupled[actor] = body, boxes, pivot, moving, spin
        corrected, angular = ((moving, incoming_spin) if host else
                              self.limit(body, boxes, pivot, moving, incoming_spin, support))
        if any(options['lock_translation']):
            corrected = tuple(0. if flag else v for flag, v in zip(options['lock_translation'], corrected))
        if any(options['lock_rotation']):
            angular = tuple(0. if flag else v for flag, v in zip(options['lock_rotation'], angular))
        if actor in self.neighbors.grounded:
            self.neighbors.grounded[actor] = corrected
            if options['swept_bounds'] and self.neighbors.horizontal:
                self.neighbors.remember_motion(actor, boxes, corrected)
        elif launch or fields or corrected != forecast:
            self.neighbors.horizontal.pop(actor, None)
        if launch or fields or corrected != forecast:
            self.neighbors.props.pop(actor, None)
            value = velocity if not fields and corrected == forecast else space.subtract(corrected, change)
            if not phys.SetLinearVelocity(value):
                return
        if launch or angular != spin:
            phys.SetAngularVelocity(angular)
        if release:
            release.launched = True
            if ignored is None:
                throws.pop(actor, None)

    def rolling_enabled(self, body):
        return body.options['rolling_contact']

    def rolling_material(self, body, friction, restitution):
        return friction, restitution

    def limit(self, body, boxes, pivot, velocity, spin, support=None):
        propelled = self.policy.propelled(body)
        opts = body.options
        static, friction, restitution = self.policy.shapes[body.kind].material
        if opts['static_friction'] is not None:
            static = opts['static_friction']
        if opts['dynamic_friction'] is not None:
            friction = opts['dynamic_friction']
        if opts['restitution'] is not None:
            restitution = opts['restitution']
        separating = self.neighbors.separating.get(body.actor, ())
        bearing = False
        flat_clear = False
        roll_loss = 0.
        rolling = (opts['rolling_contact'] and not propelled and not support and not separating
                   and self.rolling_enabled(body) and opts['contact_torque']
                   and not any(opts['lock_rotation']) and not any(opts['lock_translation']))
        penetration = 0.0
        if support:
            (fraction, normal, depth), base, speed = support
            relative = space.subtract(velocity, speed)
            closing = max(0.0, -relative[1])
            # Only traverse the actual gap. Cancel the entire remaining
            # normal speed, including gravity, instead of sharing it by mass.
            lift = min(3.0, max(0.0, depth) * 0.6 / self.step)
            relative = space.add(relative, (0, closing * (1.0 - fraction) + lift, 0))
            edge = self.neighbors.bearings.get(body.actor, (ZERO, ()))[0]
            if fraction <= 0.025 and edge == ZERO:
                relative = slide(relative, placement.UP, closing, friction, separating, static)
            velocity = space.add(speed, relative)
            bearing = True
            if closing * fraction > 0:
                self.impacts.setdefault(body, []).append((placement.UP, speed[1]))
            if edge != ZERO:
                # No floor exists under the hanging part. Apply friction at
                # the supporting edge, not at the COM or the free low corner.
                box = boxes[0]
                y = min(axis[1]*(-half if axis[1] > 0 else half)
                        for axis, half in zip(box.axes, box.half))
                arm = edge[0], y, edge[2]
                inertia = self.policy.shapes[body.kind].radius**2 / 3. + space.dot(arm, arm)
                target = space.scale(space.cross(arm, placement.UP),
                                     self.policy.gravity*self.step*(1. - support[0][0]) / inertia)
                spin = space.add(spin, target)
                contact = space.cross(spin, arm)
                slip = space.add(space.subtract(velocity, speed), contact)
                corrected = slide(slip, placement.UP, max(0., -self.gravity[1]),
                                  friction, separating, static)
                movement = space.add(speed, space.subtract(corrected, contact))
                # Roll about the supported edge, allowing the centre to drop.
                velocity = movement[0], velocity[1] - contact[1], movement[2]
                bearing = False
                self.neighbors.bearings.pop(body.actor, None)
        if self.settings.rule(body, 'block', A_ONLY)[0] != A_ONLY:
            hits, turn = (), 1.
        else:
            self.terrain.floor_slop = .01 if rolling else placement.EPSILON
            self.terrain.fast_sweep = opts["fast_sweep"]
            self.terrain.angular_ccd = opts["angular_ccd"]
            hits, turn = self.terrain.contacts(boxes, pivot, space.scale(velocity, self.step),
                                               space.scale(spin, self.step), flight=propelled,
                                               limits=self.neighbors.limits(body.actor, boxes))
            flat_clear = self.terrain.flat_clear
        if hits and propelled:
            self.policy.terrain_hit(self.world, body)
        for fraction, normal, depth in hits:
            closing = -space.dot(velocity, normal)
            if closing <= 0:
                continue
            if opts['break_impulse'] or opts['debug_draw']:
                box = min(boxes, key=lambda b: space.dot(b.center, normal) - b.radius(normal))
                point = space.add(space.subtract(box.center, space.scale(normal, box.radius(normal))),
                                  space.scale(velocity, fraction*self.step))
                self.neighbors.record(body, point, normal, closing * (body.phys.GetMass() or 0.))
            allowed = max(0.0, closing * fraction - placement.EPSILON / self.step)
            velocity = space.add(velocity, space.scale(normal, closing - allowed))
            bounce = restitution
            if rolling and normal[1] > .999:
                grip, bounce = self.rolling_material(body, friction, restitution)
                # A late landing should only brake the remaining part of the step.
                before = velocity
                velocity = slide(velocity, normal, closing*(1. - fraction), grip, (), static)
                roll_loss = sqrt(space.distance_sq(before, velocity))
            elif fraction <= 0.025:
                velocity = slide(velocity, normal, closing, friction, separating if normal[1] > 0.999 else (), static)
            if normal[1] > 0.999 and not propelled:
                bearing = True
                penetration = depth
                # PhysX damping can leave the low edge slightly below the
                # plane after a turn. Resolve that error on the next step.
                if depth:
                    velocity = space.add(velocity, (0, min(0.75, depth * 0.8 / self.step), 0))
            else:
                spin = space.scale(spin, max(0.0, 1.0 - static * self.step * 6.0))
            outgoing = bounce * closing if closing > REST_SPEED else 0.0
            if allowed or outgoing:
                self.impacts.setdefault(body, []).append((normal, outgoing))
        if bearing:
            # A pure yaw about the centre keeps the same height. The first
            # cast already checked the entire yaw envelope for higher obstacles.
            if (flat_clear and not support and boxes[0].center == pivot and
                    velocity[0] == velocity[2] == spin[0] == spin[2] == 0.):
                spin = space.scale(spin, max(0., 1. - static*self.step*6.))
                if space.dot(spin, spin) < 1e-10:
                    spin = ZERO
            else:
                velocity, spin = self.balance(body, boxes, pivot, velocity, spin, static, penetration, roll_loss)
            self.neighbors.grounded[body.actor] = velocity
        elif turn < 1.0:
            spin = space.scale(spin, turn)
        return velocity, spin

    def balance(self, body, boxes, pivot, velocity, spin, friction, penetration, roll_loss=0.):
        # Trigger shapes have no native contact torque. The upward reaction
        # acts at the low edge, not at the centre of the falling prop.
        radius = self.policy.shapes[body.kind].radius
        low = min(box.center[1] - box.radius(placement.UP) for box in boxes)
        arms = []
        for box in boxes:
            if box.center[1] - box.radius(placement.UP) > low + placement.EPSILON:
                continue
            if isinstance(box, placement.HullBox):
                arms.append(space.subtract(box.support((0.,-1.,0.)), pivot))
                continue
            arm = space.subtract(box.center, pivot)
            for axis, half in zip(box.axes, box.half):
                if abs(axis[1]) > 0.005:
                    arm = space.add(arm, space.scale(axis, -half if axis[1] > 0 else half))
            arms.append(arm)
        arm = tuple(sum(values) / float(len(arms)) for values in zip(*arms))
        edge = self.neighbors.bearings.get(body.actor, (ZERO, ()))[0]
        if edge != ZERO:
            arm = edge[0], arm[1], edge[2]
        inertia = radius * radius / 3.0 + space.dot(arm, arm)
        torque = space.scale(space.cross(arm, placement.UP), self.policy.gravity * self.step / inertia)
        spin = space.scale(space.add(spin, torque), max(0.0, 1.0 - friction * self.step * 6.0))
        if roll_loss:
            spin = rolling_spin(spin, velocity, roll_loss, radius)
        # Dissipate low-energy rocking as a face comes down. High angular
        # momentum can still carry the body over the next edge.
        axis = max(boxes[0].axes, key=lambda a: abs(a[1]))
        error = space.cross(axis, placement.UP)
        if axis[1] < 0:
            error = space.scale(error, -1)
        tilt = sqrt(space.dot(error, error))
        speed = sqrt(spin[0] ** 2 + spin[2] ** 2)
        if (edge == ZERO and not isinstance(boxes[0], placement.HullBox) and tilt < 0.15 and speed ** 2 * radius < self.policy.gravity
                and ((speed < 0.05 and tilt < 0.005) or space.dot(error, spin) * self.step >= tilt * tilt > 0)):
            spin = (error[0] / self.step, spin[1], error[2] / self.step)
        if space.dot(spin, spin) < 1e-10:
            return velocity, ZERO
        turn = space.scale(spin, self.step)
        # Let the centre rise/fall with the rotating contact. A floor must
        # not suppress the entire angular velocity on the first overlap.
        def rise(fraction):
            if not turn[0] and not turn[2]:
                return 0.
            return low - min(box.center[1] - box.radius(placement.UP)
                             for box in rotated(boxes, pivot, ZERO, turn, fraction))
        lift = rise(1.0)
        travel = space.add(space.scale(velocity, self.step), (0, lift, 0))
        fraction = self.terrain.roll_limit(boxes, pivot, travel, turn, radius, low + penetration)
        if fraction < 1.0:
            spin = space.scale(spin, fraction)
            lift = rise(fraction)
        return space.add(velocity, (0, lift / self.step, 0)), spin

    def finish(self):
        self.settings.projections[self.dimension] = self.neighbors.next_cache
        self._finish_impacts()
        if self.policy.debug_draw:
            for actor, point, normal, magnitude in self.neighbors.markers:
                body = self.world.props.get(actor)
                if body:
                    self.policy.debug_draw(body, (), None, ((point, normal, magnitude),))
        if self.policy.fracture:
            for body, (magnitude, point, normal) in self.neighbors.damage.items():
                if self.world.props.get(body.actor) is body and not body.fractured:
                    body.fractured = self.policy.fracture(body, magnitude, point, normal) is not False
        self.settings.deliver(self.dimension, self.neighbors.events)

    def _finish_impacts(self):
        for body, hits in self.impacts.items():
            if self.world.props.get(body.actor) is not body:
                continue
            velocity = body.phys.GetLinearVelocity()
            if not velocity:
                continue
            result = velocity
            for normal, outgoing in hits:
                speed = space.dot(result, normal)
                if speed <= 1e-5:
                    result = space.add(result, space.scale(normal, outgoing - speed))
            if result != velocity:
                body.phys.SetLinearVelocity(result)
