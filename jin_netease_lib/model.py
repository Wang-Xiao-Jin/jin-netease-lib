# -*- coding: utf-8 -*-
"""Per-simulation settings and hooks. Sizes are full lengths in blocks."""
from math import isinf, isnan

from jin_netease_lib import geometry, space


from jin_netease_lib.settings import Settings


def vector(values, positive=False):
    values = tuple(float(x) for x in values)
    if len(values) != 3 or any(isinf(x) or isnan(x) or (positive and x <= 0) for x in values):
        raise ValueError("Expected three finite components with valid dimensions")
    return values


class Shape(object):
    def __init__(self, size, parts=None, material=(0.8, 0.6, 0.18), center=None, inertia=None):
        self.half = space.scale(vector(size, True), 0.5)
        if parts is None:
            parts = (((0., self.half[1], 0.), self.half),)
        self.parts = tuple((vector(center), vector(half, True)) for center, half in parts)
        if not self.parts:
            raise ValueError("Empty compound shape")
        # Unit-mass diagonal with parallel-axis contributions of each part.
        weights = [h[0] * h[1] * h[2] for c, h in self.parts]
        total = sum(weights)
        self.center = tuple(sum(w * c[k] for w, (c, h) in zip(weights, self.parts)) / total
                            for k in range(3))
        self.custom_center = center is not None
        self.custom_inertia = inertia is not None
        if self.custom_center:
            self.center = vector(center)
        self.inertia = tuple(sum(w * sum(h[j] ** 2 / 3. + (c[j] - self.center[j]) ** 2
                                       for j in range(3) if j != k)
                                 for w, (c, h) in zip(weights, self.parts)) / total for k in range(3))
        if self.custom_inertia:
            self.inertia = vector(inertia, True)
        self.material = vector(material)
        if min(self.material) < 0 or self.material[2] > 1:
            raise ValueError("Expected nonnegative friction and restitution in [0, 1]")
        self.radius = space.dot(self.half, self.half) ** 0.5

    def boxes(self, foot, rotation):
        return geometry.world_boxes(self.parts, foot, rotation)


    def colliders(self, foot, rotation):
        return tuple(geometry.Box(*row) for row in self.boxes(foot, rotation))


class Convex(Shape):
    """Hull from local vertices in foot space, with optional mass overrides."""
    def __init__(self, vertices, **opts):
        points = tuple(vector(p) for p in vertices)
        if not 4 <= len(points) <= 32:
            raise ValueError('Supply 4..32 hull vertices')
        faces, edges = geometry.hull_topology(points)
        self._init_core(points, faces, edges, 0., opts)

    def _init_core(self, points, faces, edges, rounding, opts):
        low = tuple(min(row)-rounding for row in zip(*points))
        high = tuple(max(row)+rounding for row in zip(*points))
        mid = space.scale(space.add(low, high), .5)
        size = space.subtract(high, low)
        Shape.__init__(self, size, [(mid, space.scale(size, .5))], **opts)
        self.custom_center = True
        self.points = tuple(space.subtract(p, mid) for p in points)
        self.faces, self.edges, self.rounding = faces, edges, rounding
        self.radius += space.distance_sq(mid, self.center) ** .5

    def colliders(self, foot, rotation):
        center, half, axes = next(self.boxes(foot, rotation))
        return (geometry.HullBox(center, half, axes, tuple(space.rotate(p, rotation) for p in self.points),
                                 tuple(space.rotate(n, rotation) for n in self.faces), self.edges, self.rounding),)


class Sphere(Convex):
    def __init__(self, radius, **opts):
        r = vector((radius,)*3, True)[0]
        opts.setdefault('inertia', (.4*r*r,)*3)
        self._init_core(((0.,r,0.),), (), (), r, opts)
        self.volume = 4.*3.141592653589793*r**3/3.


class Capsule(Convex):
    """Upright capsule, length excludes hemispheres."""
    def __init__(self, radius, length, **opts):
        r, h, unused = vector((radius, length, 1.), True)
        self._init_core(((0.,r,0.), (0.,r+h,0.)), (), ((0,1),), r, opts)
        self.volume = 3.141592653589793*r*r*(h+4.*r/3.)


class Policy(object):
    """Create one policy per world. Override only the hooks a game needs."""
    def __init__(self, shapes, gravity, ignored=()):
        self.settings = Settings()
        self.exclusions = set()
        self.medium = self.fracture = self.debug_draw = None
        self.shapes = dict(shapes)
        self.gravity = float(gravity)
        if self.gravity <= 0 or isnan(self.gravity) or isinf(self.gravity):
            raise ValueError("Supply shapes and a positive gravity magnitude")
        self.ignored = frozenset(ignored)

    def rotation(self, body):
        return body.phys.GetQuaternion()

    def fixed(self, body):
        return body.anchored

    def link(self, world, body):
        return None

    def active(self, body):
        return False

    def propelled(self, body):
        return False

    def fixed_pairs(self, world):
        return ((j.body.actor, j.parent.actor) for j in getattr(world, 'joints', ())
                if j.key is not None and j.parent and j.mode == 'fixed')

    def ignore_actor(self, body):
        return None

    def ignore_pair(self, world, body):
        return ()

    def impact(self, world, body, actor):
        pass

    def terrain_hit(self, world, body):
        pass

    def parked(self, world, body, rotation):
        pass

    def awake(self, world, body):
        pass


class SoftBody(object):
    '''XPBD distance mesh. Use diagonal/tetrahedral braces for volume support.'''
    def __init__(self, points, edges, pinned=(), compliance=.0001, damping=.4,
                 tear=None, radius=.02, iterations=6):
        self.points = [vector(p) for p in points]
        self.velocity = [(0., 0., 0.)] * len(self.points)
        self.compliance, self.damping, self.radius = vector((compliance, damping, radius))
        self.pinned = set(pinned)
        self.iterations, self.tear, self.enabled = iterations, tear, True
        if (not self.points or min(compliance, damping, radius) < 0 or type(iterations) is not int
                or not 1 <= iterations <= 64 or (tear is not None and not 1 < tear < float('inf'))
                or any(type(k) is not int or not 0 <= k < len(self.points) for k in self.pinned)):
            raise ValueError('Invalid soft body')
        self.edges, self.broken = [], []
        for i, j in edges:
            if min(i, j) < 0 or max(i, j) >= len(self.points):
                raise ValueError('Unknown node')
            rest = space.distance_sq(self.points[i], self.points[j]) ** .5
            if rest < 1e-8:
                raise ValueError('Coincident nodes')
            self.edges.append((i, j, rest))

    def impulse(self, index, delta):
        if self.enabled and index not in self.pinned:
            self.velocity[index] = space.add(self.velocity[index], vector(delta))

    def step(self, dt, acceleration=(0., -20., 0.), collide=None):
        if not self.enabled or dt <= 0:
            return
        substeps = max(1, min(12, int(dt * 60 + .999999)))
        h = float(dt) / substeps
        for unused in range(substeps):
            old = self.points[:]
            for i, p in enumerate(old):
                if i not in self.pinned:
                    v = space.add(self.velocity[i], space.scale(acceleration, h))
                    self.points[i] = space.add(p, space.scale(v, h))
            alpha = self.compliance / (h*h)
            lagrange = [0.] * len(self.edges)
            torn = set()
            for iteration in range(self.iterations):
                for k, (i, j, rest) in enumerate(self.edges):
                    if k in torn:
                        continue
                    delta = space.subtract(self.points[j], self.points[i])
                    length = space.dot(delta, delta) ** .5
                    a, b = int(i not in self.pinned), int(j not in self.pinned)
                    if length < 1e-9 or a+b == 0:
                        continue
                    if self.tear and length > rest * self.tear:
                        torn.add(k)
                        self.broken.append((i, j))
                        continue
                    change = (rest - length - alpha * lagrange[k]) / (a + b + alpha)
                    lagrange[k] += change
                    self.points[i] = space.add(self.points[i], space.scale(delta, -a*change/length))
                    self.points[j] = space.add(self.points[j], space.scale(delta, b*change/length))
                if collide:
                    for i, point in enumerate(self.points):
                        if i not in self.pinned:
                            self.points[i] = collide(point, self.radius)
            if torn:
                self.edges = [edge for k, edge in enumerate(self.edges) if k not in torn]
            self.velocity = [space.scale(space.subtract(p, q), 1. / (h * (1. + h*self.damping)))
                             for p, q in zip(self.points, old)]


def field_delta(shape, mass, boxes, speed, options, sample, gravity, dt):
    '''Fluid surface is world Y. Flow and wind are medium velocities.'''
    wet, total = 0., 0.
    surface = sample.get('surface')
    if surface is not None:
        for box in boxes:
            r = box.radius(geometry.UP)
            volume = 8. * box.half[0] * box.half[1] * box.half[2]
            volume = getattr(shape, 'volume', volume)
            wet += volume * min(1., max(0., (surface - box.center[1] + r) / (2.*r)))
            total += volume
    fraction = wet / total if total else 0.
    lift = gravity * wet * options['buoyancy'] / mass if mass and mass > 0 else 0.
    delta = (0., lift*dt, 0.)
    for key, rate in (('wind', options['air_drag']*(1.-fraction)), ('flow', options['water_drag']*fraction)):
        if rate:
            flow = vector(sample.get(key, (0., 0., 0.)))
            relative = space.subtract(flow, speed)
            delta = space.add(delta, space.scale(relative, 1. - 1./(1.+rate*dt)))
    return delta
