# -*- coding: utf-8 -*-
from itertools import product
from jin_netease_lib.settings import IGNORE, SENSOR, A_ONLY, B_ONLY, BOTH

from jin_netease_lib import geometry as placement, space
from jin_netease_lib.sweep import ZERO, axis_box, cast, axes_for, rotated, bounds

SKIN = 0.015
CELL_SIZE = 4
PASSIVE = ('minecraft:item', 'minecraft:xp_orb', 'minecraft:area_effect_cloud')


def external(factory, actor, step):
    phys = factory.CreatePhysx(actor)
    custom = phys.IsDefaultPxActor() is False
    bounds = placement.entity_bounds(factory, actor)
    if custom:
        velocity = phys.GetLinearVelocity() or ZERO
        if not bounds:
            foot = factory.CreatePos(actor).GetFootPos()
            bounds = (foot, foot) if foot else None
    elif bounds:
        motion = factory.CreateActorMotion(actor).GetMotion()
        velocity = space.scale(motion, 1.0 / step) if isinstance(motion, (tuple, list)) else ZERO
    else:
        return None, ZERO
    return axis_box(*bounds) if bounds else None, velocity


def first_hit(boxes, targets, travel, skin=0.0):
    closest = None
    for box in boxes:
        for target in targets:
            hit = cast(box, target, travel, skin)
            if hit and (not closest or hit[0] < closest[0] or (hit[0] == closest[0] and hit[2] > closest[2])):
                closest = hit
    return closest


def correction(hit, velocity, speed, step):
    fraction, normal, depth = hit
    relative = space.dot(space.subtract(velocity, speed), normal)
    separation = min(3.0, max(0.0, depth) * 0.6 / step)
    return max(0.0, separation - relative * (1.0 - fraction))



def _clip(points, center, axis, extent):
    """Clip an incident face against one reference side plane."""
    if not points:
        return []
    out = []
    prev = points[-1]
    before = space.dot(space.subtract(prev, center), axis) - extent
    for point in points:
        after = space.dot(space.subtract(point, center), axis) - extent
        if (before <= 0) != (after <= 0):
            out.append(space.add(prev, space.scale(space.subtract(point, prev), before / (before - after))))
        if after <= 0:
            out.append(point)
        before, prev = after, point
    return out


def manifold(a, b, normal, offset=ZERO):
    """World contacts in B's moving frame at the swept time of impact."""
    a = placement.Box(space.add(a.center, offset), a.half, a.axes)
    def face(box):
        return max(range(3), key=lambda k: abs(space.dot(normal, box.axes[k])))
    i, j = face(a), face(b)
    if abs(space.dot(normal, a.axes[i])) > abs(space.dot(normal, b.axes[j])):
        a, b, i, j = b, a, j, i
        normal = space.scale(normal, -1)
    if abs(space.dot(normal, b.axes[j])) > .99999:
        depth = b.half[j]
        axis = a.axes[i]
        center = space.add(a.center, space.scale(axis, -a.half[i] if space.dot(axis, normal) > 0 else a.half[i]))
        u, v = [space.scale(a.axes[k], a.half[k]) for k in range(3) if k != i]
        poly = [space.add(center, space.add(space.scale(u, x), space.scale(v, y)))
                for x, y in ((1, 1), (1, -1), (-1, -1), (-1, 1))]
        for k in range(3):
            if k != j:
                for sign in (1., -1.):
                    poly = _clip(poly, b.center, space.scale(b.axes[k], sign), b.half[k])
        poly = _clip(poly, b.center, normal, depth + SKIN + 1e-6)
        if poly:
            if len(poly) > 4:
                poly = [poly[k * len(poly) // 4] for k in range(4)]
            return tuple(space.add(pt, space.scale(normal, .5 * (depth - space.dot(
                space.subtract(pt, b.center), normal)))) for pt in poly)
    # Edge contact. Alternate projections onto the two oriented boxes.
    point = a.center
    for _ in range(4):
        point = placement.nearest_point(point, b.center, b.half, b.axes)
        point = placement.nearest_point(point, a.center, a.half, a.axes)
    return (point,)


def use_patch(options):
    return (options['support_polygon'] and options['manifold'] and options['contact_torque']
            and options['gravity_enabled'] and not any(options['lock_rotation']))


def reaction_arm(points, pivot):
    """Horizontal lever from the mass centre to the closest load-bearing point."""
    vertices = sorted(set((p[0]-pivot[0], p[2]-pivot[2]) for p in points))
    if not vertices:
        return ZERO
    def side(a, b, c):
        return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])
    def chain(seq):
        out = []
        for p in seq:
            while len(out) >= 2 and side(out[-2], out[-1], p) <= 0.:
                out.pop()
            out.append(p)
        return out[:-1]
    hull = chain(vertices) + chain(reversed(vertices)) or vertices
    best = None
    inside = len(hull) >= 3
    for i, end in enumerate(hull):
        start = hull[i-1]
        if side(start, end, (0., 0.)) < 0.:
            inside = False
        x, z = start
        dx, dz = end[0]-x, end[1]-z
        length = dx*dx + dz*dz
        t = max(0., min(1., -(x*dx+z*dz)/length)) if length else 0.
        x, z = x + dx*t, z + dz*t
        entry = x*x + z*z, x, z
        if best is None or entry < best:
            best = entry
    if inside or best[0] <= placement.EPSILON**2:
        return ZERO
    return best[1], 0., best[2]


def bearing_patch(boxes, pivot, contacts):
    # Only level box faces can form a planar bridge. Curves, edges and
    # compound shapes retain their existing lowest-feature response.
    if len(boxes) != 1 or isinstance(boxes[0], placement.HullBox):
        return None
    box = boxes[0]
    if max(abs(a[1]) for a in box.axes) < .70:
        return None
    points, bases = [], []
    for other, parts, offset in contacts:
        if len(parts) != 1:
            return None
        part = parts[0]
        if isinstance(part, placement.HullBox) or max(abs(a[1]) for a in part.axes) < .99998:
            return None
        face = manifold(box, part, placement.UP, offset)
        if len(face) < 3:
            return None
        points.extend(face)
        bases.append(other)
    if points:
        return reaction_arm(points, pivot), tuple(bases)
    return None


def spin_response(body, shape, axes, mass, arm, normal, opts):
    if not opts['contact_torque'] or all(opts['lock_rotation']):
        return ZERO, 0.
    torque = space.cross(arm, normal)
    if space.dot(torque, torque) < 1e-12:
        return ZERO, 0.
    get_tensor = getattr(body.phys, 'GetMassSpaceInertiaTensor', None)
    tensor = get_tensor() if get_tensor and not shape.custom_inertia else None
    if not isinstance(tensor, (tuple, list)) or len(tensor) != 3 or min(tensor) <= 1e-9:
        tensor = tuple(mass * x for x in shape.inertia)
    delta = ZERO
    for axis, value in zip(axes, tensor):
        delta = space.add(delta, space.scale(axis, space.dot(torque, axis) / value))
    if any(opts['lock_rotation']):
        delta = tuple(0. if flag else v for flag, v in zip(opts['lock_rotation'], delta))
    return delta, max(0., space.dot(torque, delta))


def center_of(shape, first):
    center = first.center
    for axis, local, com in zip(first.axes, shape.parts[0][0], shape.center):
        center = space.add(center, space.scale(axis, com - local))
    return center


def patch_center(boxes, others, travel, hit, multiple):
    shift = space.scale(travel, hit[0])
    parts = []
    for a in boxes:
        for b in others:
            candidate = hit if len(boxes) == len(others) == 1 else cast(a, b, travel, SKIN)
            if candidate and abs(candidate[0] - hit[0]) < 1e-5 and space.dot(candidate[1], hit[1]) > .9999:
                if isinstance(a, placement.HullBox):
                    parts.append(space.add(a.support(space.scale(hit[1], -1.)), shift))
                elif isinstance(b, placement.HullBox):
                    parts.append(b.support(hit[1]))
                else:
                    parts.extend(manifold(a, b, hit[1], shift))
    if parts and not multiple:
        return min(parts, key=lambda p: space.distance_sq(p, boxes[0].center))
    if not parts:
        return placement.nearest_point(boxes[0].center, others[0].center, others[0].half, others[0].axes)
    return tuple(sum(values) / float(len(parts)) for values in zip(*parts))


def turn_envelope(boxes, pivot, turn, limits=None):
    """Bound all orientations between zero and turn without sampling."""
    low, high = limits or bounds(boxes)
    if turn == ZERO:
        return low, high
    # The projection of every point's velocity on axis i is at most
    # its distance to the pivot times the angular speed perpendicular to i.
    radius = max(space.distance_sq(box.center, pivot)**.5 + space.dot(box.half, box.half)**.5
                 for box in boxes)
    x, y, z = turn
    pad = (radius*(y*y+z*z)**.5, radius*(x*x+z*z)**.5, radius*(x*x+y*y)**.5)
    return space.subtract(low, pad), space.add(high, pad)


def planar_bounds(envelope, velocity, dt):
    low, high = envelope
    dx, dz = velocity[0]*dt, velocity[2]*dt
    return (low[0]+min(0.,dx)-1e-7, high[0]+max(0.,dx)+1e-7,
            low[2]+min(0.,dz)-1e-7, high[2]+max(0.,dz)+1e-7)


def reachable(moving, target, travel):
    """Travel is relative translation. Touching remains a candidate."""
    low, high = moving
    other_low, other_high = target
    for i in (0, 1, 2):
        d = travel[i]
        if (high[i] + (d if d > 0 else 0.) < other_low[i] - 1e-7 or
                low[i] + (d if d < 0 else 0.) > other_high[i] + 1e-7):
            return False
    return True


class Neighbors(object):
    def __init__(self, world, dimension, step, policy):
        self.policy = policy
        self.spins = {}
        self.settings = policy.settings
        self.events = {}
        self.types = {}
        self.passive = policy.ignored.union(PASSIVE)
        self.world = world
        self.dimension = dimension
        self.step = step
        self.cells = {}
        self.external_cells = {}
        self.envelopes = {}
        self.poses = {}
        self.horizontal = {}
        self.bearings = {}
        self.ordinary = {}
        self.props = {}
        self.pairs = set()
        self.fast = set()
        self.cache = self.settings.projections.get(dimension, {})
        self.next_cache = {}
        self.grounded = {}
        self.separating = {}
        self.damage = {}
        self.markers = []

    def record(self, body, point, normal, impulse):
        opts = body.options
        if opts['debug_draw']:
            self.markers.append((body.actor, point, normal, impulse))
        threshold = opts['break_impulse']
        if threshold and impulse >= threshold and not body.fractured:
            if body not in self.damage or self.damage[body][0] < impulse:
                self.damage[body] = impulse, point, normal

    def cell_actors(self, key):
        if key not in self.cells:
            low = tuple(value * CELL_SIZE - 2 for value in key)
            high = tuple((value + 1) * CELL_SIZE + 2 for value in key)
            actors = self.world.game.GetEntitiesInSquareArea(None, low, high, self.dimension) or ()
            self.cells[key] = tuple(actors)
        return self.cells[key]

    def external_cell(self, key):
        if key not in self.external_cells:
            props = self.world.props
            self.external_cells[key] = tuple(a for a in self.cell_actors(key) if a not in props)
        return self.external_cells[key]

    def actors(self, box, travel, external_only=False):
        cell = self.external_cell if external_only else self.cell_actors
        radius = space.dot(box.half, box.half) ** 0.5
        if radius + max(map(abs, travel)) <= 1.0:
            x, y, z = box.center
            return cell((int(x // CELL_SIZE), int(y // CELL_SIZE), int(z // CELL_SIZE)))
        start = tuple(int((pos - radius + min(0, delta)) // CELL_SIZE) for pos, delta in zip(box.center, travel))
        end = tuple(int((pos + radius + max(0, delta)) // CELL_SIZE) for pos, delta in zip(box.center, travel))
        if start == end:
            return cell(start)
        actors = set()
        for key in product(*(range(low, high + 1) for low, high in zip(start, end))):
            actors.update(cell(key))
        return sorted(actors)

    def type_of(self, actor):
        if actor not in self.types:
            self.types[actor] = self.world.factory.CreateEngineType(actor).GetEngineTypeStr()
        return self.types[actor]

    def entity(self, actor):
        if actor not in self.ordinary:
            if self.type_of(actor) in self.passive:
                self.ordinary[actor] = None, ZERO
            else:
                self.ordinary[actor] = external(self.world.factory, actor, self.step)
        return self.ordinary[actor]

    def colliders(self, body, foot, rotation):
        cached = self.poses.get(body.actor)
        if cached and cached[0] == foot and cached[1] == rotation:
            return cached[2]
        boxes = self.policy.shapes[body.kind].colliders(foot, rotation)
        self.poses[body.actor] = foot, rotation, boxes
        self.envelopes.pop(body.actor, None)
        self.horizontal.pop(body.actor, None)
        return boxes

    def limits(self, actor, boxes):
        cached = self.poses.get(actor)
        if not cached or cached[2] is not boxes:
            return bounds(boxes)
        if actor not in self.envelopes:
            self.envelopes[actor] = bounds(boxes)
        return self.envelopes[actor]

    def remember_motion(self, actor, boxes, speed):
        # Only reuse an envelope for the exact sampled pose. Horizontal
        # bounds include stationary bodies as well as the predicted motion.
        if actor not in self.envelopes:
            self.envelopes[actor] = bounds(boxes)
        self.horizontal[actor] = (self.grounded.get(actor),
                                  planar_bounds(self.envelopes[actor], speed, self.step))

    def prop(self, actor):
        if actor not in self.props:
            prop = self.world.props[actor]
            foot = self.world.pos(actor)
            boxes = ()
            rotation = self.policy.rotation(prop) if foot else None
            cached = getattr(prop, 'park_geometry', None) if prop.parked else None
            # The engine may relocate an asleep actor. Revalidate the actual
            # pose once per step, including rotations about a stationary foot.
            if (cached and cached[0] is self.policy.shapes[prop.kind] and
                    cached[1] == foot and cached[2] == rotation and
                    self.settings.resolve(prop)['contact_cache']):
                boxes = cached[3]
                self.poses[actor] = foot, rotation, boxes
                self.envelopes[actor] = prop.envelope
            elif rotation:
                boxes = self.colliders(prop, foot, rotation)
            self.props[actor] = boxes, prop.phys.GetLinearVelocity() or ZERO
        return self.props[actor]

    def incoming(self, body, box, boxes, velocity, ignored):
        for actor in self.actors(box, space.scale(velocity, self.step), True):
            if actor in self.world.props or actor in (ignored, body.actor, self.policy.ignore_actor(body)):
                continue
            layer = 'player' if self.type_of(actor) == 'minecraft:player' else 'mob'
            mode, events = self.settings.rule(body, layer, A_ONLY)
            if mode == IGNORE or (mode == SENSOR and not events):
                continue
            other, speed = self.entity(actor)
            if not other:
                continue
            relative = space.scale(space.subtract(velocity, speed), self.step)
            if any(abs(a - b) > half + box.radius(axis) + abs(delta) + SKIN
                   for a, b, half, axis, delta in zip(box.center, other.center, other.half, placement.WORLD_AXES, relative)):
                continue
            hit = first_hit(boxes, (other,), relative, SKIN)
            if hit:
                if events:
                    self.events[body.actor, actor] = body.actor, actor, events
                if mode == A_ONLY:
                    yield hit, speed, actor

    def approaching(self, body, box):
        for hit, speed, actor in self.incoming(body, box, (box,), ZERO, None):
            if space.dot(hit[1], speed) > .01:
                return True
        return False

    def push(self, body, box, velocity, ignored, parts=None):
        for hit, speed, actor in sorted(self.incoming(body, box, parts or (box,), velocity, ignored),
                                        key=lambda contact: contact[0][0]):
            amount = correction(hit, velocity, speed, self.step)
            if amount:
                other, _ = self.entity(actor)
                velocity = self.respond(body, parts or (box,), velocity, None, (other,), speed, hit, amount, True)
            if self.policy.active(body):
                self.policy.impact(self.world, body, actor)
        return velocity

    def contact(self, body, other, boxes, others, relative):
        if (len(boxes) != 1 or len(others) != 1 or not body.options['contact_cache']
                or not self.settings.resolve(other)['contact_cache']
                or isinstance(boxes[0], placement.HullBox) or isinstance(others[0], placement.HullBox)):
            return first_hit(boxes, others, relative)
        a, b = boxes[0], others[0]
        # Cache only axes/radii. Positions, speeds, contact time and impulses
        # are recomputed even when a resting pair shares its previous axes.
        key = body.actor, other.actor
        pose = a.axes, b.axes, a.half, b.half
        entry = self.cache.get(key)
        if entry and entry[0] == pose:
            if self.settings.enabled():
                stats = self.settings.stats
                stats['cache_hits'] = stats.get('cache_hits', 0) + 1
        else:
            axes = axes_for(a.axes, b.axes)
            entry = pose, axes, dict((n, a.radius(n)+b.radius(n)) for n in axes)
        hit = cast(a, b, relative, axes=entry[1], radii=entry[2])
        if hit:
            self.next_cache[key] = entry
        return hit

    def angular_hit(self, body, boxes, others, relative):
        spin = self.spins.get(body.actor, ZERO)
        if not others or spin == ZERO or not body.options['angular_ccd']:
            return None
        shape = self.policy.shapes[body.kind]
        turn = space.scale(spin, self.step)
        arc = space.dot(turn, turn)**.5 * shape.radius
        if arc < .01:
            return None
        pivot = center_of(shape, boxes[0])
        reach = shape.radius + space.dot(relative, relative)**.5
        if all(space.distance_sq(pivot, b.center) > (reach + space.dot(b.half, b.half)**.5)**2 for b in others):
            return None
        width = min(min(b.half) for b in boxes + others)
        count = min(96, max(2, int(arc / max(.002, min(.03, width * .75))) + 1))
        for i in range(1, count+1):
            t = float(i)/count
            shifted = tuple(rotated(boxes, pivot, relative, turn, t))
            hit = first_hit(shifted, others, ZERO)
            if hit:
                return float(i-1)/count, hit[1], 0.
        return None

    def transfer(self, body, box, boxes, velocity):
        support = None
        candidates = []
        self.bearings.pop(body.actor, None)
        ignored = self.policy.ignore_pair(self.world, body)
        actors = self.actors(box, space.scale(velocity, self.step))
        moving = None
        prune = body.options['swept_bounds']
        if self.fast and body.options['relative_ccd']:
            actors = sorted(self.fast.union(actors))
        # Project the XZ part once per body. This is a subset of reachable():
        # falling and stationary candidates can be rejected before rule lookup.
        planar = None
        if prune and len(actors) >= 8:
            pivot = center_of(self.policy.shapes[body.kind], boxes[0])
            spin = self.spins.get(body.actor, ZERO)
            moving = turn_envelope(boxes, pivot, space.scale(spin, self.step), self.limits(body.actor, boxes))
            planar = planar_bounds(moving, velocity, self.step)
        for actor in actors:
            if planar:
                entry = self.horizontal.get(actor)
                if entry and entry[0] is self.grounded.get(actor):
                    area = entry[1]
                    if (planar[1] < area[0] or planar[0] > area[1] or
                            planar[3] < area[2] or planar[2] > area[3]):
                        continue
            if actor in ignored or actor == body.actor or actor not in self.world.props:
                continue
            pair = frozenset((body.actor, actor))
            if pair in self.pairs or pair in self.policy.exclusions:
                continue
            other = self.world.props[actor]
            mode, events = self.settings.rule(body, self.settings.layer(other), BOTH)
            if mode in (IGNORE, B_ONLY) or (mode == SENSOR and not events):
                continue
            others, speed = self.prop(actor)
            fixed = self.policy.fixed(other)
            base = ZERO if fixed or other.parked else self.grounded.get(actor)
            # Compare both actors at the same time. A's forecast already
            # contains gravity; omitting it on B invents a tangential offset.
            if (base is None and not self.policy.link(self.world, other)
                    and self.settings.resolve(other)['gravity_enabled']):
                speed = space.add(speed, (0., -self.policy.gravity * self.step, 0.))
            if mode == A_ONLY:
                fixed = True
                base = speed if base is None else base
            if base is not None:
                speed = base
            relative = space.scale(space.subtract(velocity, speed), self.step)
            if prune and others:
                if moving is None:
                    pivot = center_of(self.policy.shapes[body.kind], boxes[0])
                    spin = self.spins.get(body.actor, ZERO)
                    moving = turn_envelope(boxes, pivot, space.scale(spin, self.step), self.limits(body.actor, boxes))
                # Each Frame owns its cache. A response can invalidate a
                # velocity but cannot change the sampled pose mid-step.
                if actor not in self.envelopes:
                    self.envelopes[actor] = bounds(others)
                if planar and (not entry or entry[0] is not self.grounded.get(actor)):
                    # Include zero travel as well as the current velocity so
                    # a newly parked body remains inside the interval.
                    self.remember_motion(actor, others, speed)
                if not reachable(moving, self.envelopes[actor], relative):
                    continue
            hit = self.contact(body, other, boxes, others, relative)
            if not hit:
                hit = self.angular_hit(body, boxes, others, relative)
                if hit and mode != SENSOR:
                    self.spins[body.actor] = space.scale(self.spins[body.actor], hit[0])
            if not hit:
                continue
            if events:
                self.events[pair] = body.actor, actor, events
            if mode == SENSOR:
                continue
            # The upper body resolves a bearing contact after the lower one's
            # ground constraint. Do not consume this pair from underneath.
            if mode == BOTH and hit[1][1] < -0.999 and velocity[1] <= 0 and not (self.policy.active(body) or self.policy.active(other)):
                continue
            self.pairs.add(pair)
            if self.policy.active(body):
                self.policy.impact(self.world, body, actor)
            if mode == BOTH and self.policy.active(other):
                self.policy.impact(self.world, other, body.actor)
            amount = correction(hit, velocity, speed, self.step)
            if not amount:
                continue
            if abs(hit[1][1]) < 0.001:
                if hit[2] <= placement.EPSILON:
                    # Ignore roundoff at a shared edge, but retain a real impact.
                    amount = max(0., -space.dot(relative, hit[1]) * (1. - hit[0]) / self.step)
                    if amount < 0.001:
                        continue
                else:
                    # Floor friction must not eat the whole depenetration
                    # velocity and leave this pair pushing on every step.
                    speed_limit = min(3., hit[2] * 0.6 / self.step)
                    self.separating.setdefault(body.actor, []).append((hit[1], speed_limit))
                    self.separating.setdefault(actor, []).append((space.scale(hit[1], -1), speed_limit))
            patch_enabled = use_patch(body.options)
            bearing = hit[1][1] > .999
            if (base is not None and patch_enabled and .7 < hit[1][1] <= .999 and
                    len(boxes) == len(others) == 1 and velocity[1] <= base[1] and
                    not self.policy.active(body)):
                # On a ledge, SAT returns the normal of the tilting underside.
                # Only accept it if the horizontal top actually carries an edge.
                pivot = center_of(self.policy.shapes[body.kind], boxes[0])
                test = bearing_patch(boxes, pivot, [(other, others, space.scale(relative, hit[0]))])
                bearing = test is not None and test[0] != ZERO
            if base is not None and bearing and not self.policy.active(body):
                if support is None or hit[0] < support[0][0]:
                    support = hit, other, base
                if patch_enabled:
                    candidates.append((other, others, space.scale(relative, hit[0]), hit[0]))
                continue
            velocity = self.respond(body, boxes, velocity, other, others, speed, hit, amount, fixed)
            # Both linear and angular velocities may have changed.
            planar = moving = None
            self.horizontal.pop(body.actor, None)
        if candidates:
            pivot = center_of(self.policy.shapes[body.kind], boxes[0])
            patch = bearing_patch(boxes, pivot, [(b, parts, move) for b, parts, move, t in candidates
                                                 if t <= support[0][0] + .025])
            if patch:
                self.bearings[body.actor] = patch
        return velocity, support

    def respond(self, body, boxes, velocity, other, others, speed, hit, amount, fixed):
        n = hit[1]
        ma = body.phys.GetMass()
        mb = None if fixed else other.phys.GetMass()
        if not ma or ma <= 0 or (not fixed and (not mb or mb <= 0)):
            return velocity
        cfg = self.settings.resolve(body)
        cfg2 = None if fixed else self.settings.resolve(other)
        inverse = 1. / ma + (0. if fixed else 1. / mb)
        delta, arm, target = ZERO, ZERO, None
        active = cfg['contact_torque'] or (cfg2 and cfg2['contact_torque'])
        point = boxes[0].center
        if active:
            shape = self.policy.shapes[body.kind]
            travel = space.scale(space.subtract(velocity, speed), self.step)
            point = patch_center(boxes, others, travel, hit, cfg['manifold'])
            pivot = space.add(center_of(shape, boxes[0]), space.scale(travel, hit[0]))
            arm = space.subtract(point, pivot)
            delta, resistance = spin_response(body, shape, boxes[0].axes, ma, arm, n, cfg)
            inverse += resistance
            spin = self.spins.get(body.actor, ZERO)
            angular = space.dot(space.cross(spin, arm), n)
            if not fixed and cfg2['contact_torque']:
                shape2 = self.policy.shapes[other.kind]
                arm2 = space.subtract(point, center_of(shape2, others[0]))
                change, resistance = spin_response(other, shape2, others[0].axes, mb, arm2, n, cfg2)
                inverse += resistance
                if resistance > 1e-10:
                    target = point
                    angular -= space.dot(space.cross(other.phys.GetAngularVelocity() or ZERO, arm2), n)
            # A separating point should not receive a second bounce.
            if hit[2] <= placement.EPSILON:
                amount = max(0., amount - angular * (1. - hit[0]))
        if amount <= 1e-8:
            return velocity
        impulse = amount / inverse
        if not fixed:
            if not other.impulse(self.world, space.scale(n, -impulse / mb), target, contact=True):
                return velocity
            self.props.pop(other.actor, None)
            self.horizontal.pop(other.actor, None)
            self.grounded.pop(other.actor, None)
        self.record(body, point, n, impulse)
        if not fixed:
            self.record(other, point, space.scale(n, -1), impulse)
        if delta != ZERO:
            self.spins[body.actor] = space.add(self.spins.get(body.actor, ZERO), space.scale(delta, impulse))
        return space.add(velocity, space.scale(n, impulse / ma))
