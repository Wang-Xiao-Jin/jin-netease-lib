# -*- coding: utf-8 -*-
from math import floor, isinf, radians, sin, sqrt, tan

from jin_netease_lib import space
from jin_netease_lib.depth_light import MATERIAL, DepthLights, DragonLights

SHADER_SDK_VERSION = '3.10'
BASE_RADIUS = 5.
VOLUME_PERCENT = 25


class PixelGrid(object):
    DEFAULT_PIXELS = 32
    RESOLUTIONS = (2, 4, 8, 16, 32, 64, 128)

    def __init__(self, pixels=DEFAULT_PIXELS, sizing='per_block', anchor='world', smooth=False):
        if pixels not in self.RESOLUTIONS or sizing not in ('per_block', 'fixed'):
            raise ValueError('Expected 2..128 pixels in powers of two and per_block or fixed sizing')
        if anchor not in ('world', 'light') or not isinstance(smooth, bool):
            raise ValueError('Expected world or light anchor and boolean smoothing')
        self.pixels = pixels
        self.sizing = sizing
        self.anchor = anchor
        self.smooth = smooth

    def encode(self, light, eye, volume):
        fixed = self.sizing == 'fixed'
        world = self.anchor == 'world'
        flags = (self.RESOLUTIONS.index(self.pixels) + 1) * 8 + 4 * fixed + 2 * world + self.smooth
        packed = flags * 64 + int(sqrt(max(0., min(4., volume))) * 31.5 + .5)
        if not world:
            return space.subtract(light.position, eye), float(packed * 4096)
        span = 1.
        if fixed:
            beam = light.beam
            if beam is None:
                span = 2. * light.radius
            else:
                span = beam.length if beam.start else 2. * beam.end
        step = span / self.pixels
        origin = []
        for coord, camera in zip(light.position, eye):
            cell, phase = divmod(int(floor(coord / step * 16. + .5)), 16)
            origin.append(cell * step - camera)
            packed = packed * 16 + phase
        return tuple(origin), float(packed)


class Profile(object):
    def __init__(self, radius, level, volume, duration, color, flicker=False, merge_radius=0., merge_seconds=0., grid=None):
        if radius <= 0 or duration <= 0 or not 0. <= level <= 1. or not 0. <= volume <= 1.:
            raise ValueError("Expected positive radius/duration and normalized level/volume")
        self.merge_radius = merge_radius
        self.merge_seconds = merge_seconds
        self.grid = grid
        self.scale = radius / BASE_RADIUS
        self.level = level
        self.volume = volume
        self.duration = duration
        self.color = color
        self.flicker = flicker


BUDGETS = (0, 8, 16)


def in_range(position, eye, radius):
    east = position[0] - eye[0]
    height = position[1] - eye[1]
    south = position[2] - eye[2]
    reach = 32. + radius
    return east * east + height * height + south * south <= reach * reach


def fade(fraction):
    fraction = min(1., max(0., fraction))
    return 1. - fraction * fraction * (3. - 2. * fraction)


class Daylight(object):
    def __init__(self, time, blocks, game):
        self.time = time
        self.blocks = blocks
        self.game = game
        self.reset()

    def reset(self):
        self.next_update = 0.
        self.sun = 0.
        self.tops = {}

    def update(self, lights, now):
        if now >= self.next_update:
            self.next_update = now + .25
            self.tops.clear()
            self.sun = 0.
            if self.game.GetCurrentDimension() == 0:
                ticks = self.time.GetTime()
                if ticks is not None:
                    distance = abs((ticks + 6000) % 24000 - 12000)
                    self.sun = fade((distance - 5000.) / 3000.)
        for light in lights:
            light.exposure = 1.
            if self.sun:
                east, height, south = light.position
                column = int(floor(east)), int(floor(south))
                if column not in self.tops:
                    self.tops[column] = self.blocks.GetTopBlockHeight(column)
                top = self.tops[column]
                if top is not None and top <= floor(height):
                    light.exposure -= .6 * self.sun


class Beam(object):
    def __init__(self, direction, length, start, end, softness):
        norm = sqrt(space.dot(direction, direction))
        if not norm > 0. or isinf(norm) or not 0. < length or isinf(length):
            raise ValueError('Expected finite nonzero direction and positive length')
        if not 0. < end or isinf(end) or not 0. <= softness <= 1.:
            raise ValueError('Expected positive radius and normalized softness')
        self.axis = space.scale(direction, 1. / norm)
        self.length = length
        self.start = start
        self.end = end
        self.inner = 1. - softness

    def visible(self, origin, eye):
        east, height, south = space.subtract(eye, origin)
        right, up, forward = self.axis
        along = max(0., min(self.length, east * right + height * up + south * forward))
        east -= along * right
        height -= along * up
        south -= along * forward
        reach = 32. + self.end
        return east * east + height * height + south * south <= reach * reach


class Light(object):
    def __init__(self, profile, position, now, owner, radius=BASE_RADIUS, color=None, beam=None):
        self.beam = beam
        self.level, self.duration, self.scale = profile.level, profile.duration, profile.scale
        self.volume_scale = profile.volume * 100. / VOLUME_PERCENT
        self.exposure = 1.
        self.phase = position[0] * 1.7 + position[2] * 2.3 if profile.flicker else None
        self.hold = .65 if owner is not None else .25
        if color is None:
            color = profile.color
        self.tint = color
        self.radius = max(BASE_RADIUS, radius) * self.scale
        self.color = tuple(((color >> shift) & 255) / 255. for shift in (16, 8, 0))
        self.owner = owner
        self.profile = profile
        self.grid = profile.grid
        self.position = position
        self.updated = now

    def intensity(self, now):
        age = (now - self.updated) / self.duration
        gain = self.level * self.exposure
        if age > self.hold:
            gain *= fade((age - self.hold) / (1. - self.hold))
        if self.phase is not None:
            gain *= .94 + .04 * sin(18.7 * now + self.phase) + .02 * sin(31.1 * now - self.phase)
        return gain

    def priority(self, eye):
        return self.level * self.radius / (16. + space.distance_sq(eye, self.position))

    def visible(self, eye):
        if self.beam is not None:
            return self.beam.visible(self.position, eye)
        return in_range(self.position, eye, self.radius)


class Lighting(object):
    def __init__(self, api, dragon_writer=None, daylight=None, light_query=None, material=MATERIAL):
        self.material = material
        self.light_query = light_query
        self.api = api
        self.daylight = daylight
        self.dragon_writer = dragon_writer
        self.lights = []
        self.pruned_at = None
        self.emitters = {}
        self.depth = None
        self.on_fallback = None
        self.limit = BUDGETS[1]
        self.radius = BASE_RADIUS
        self.volume = VOLUME_PERCENT / 100.
        self.grid = None

    def set_pixel_grid(self, pixels=PixelGrid.DEFAULT_PIXELS, sizing='per_block', anchor='world', smooth=False):
        self.grid = None if pixels == 0 else PixelGrid(pixels, sizing, anchor, smooth)

    def select_backend(self, backend, sdk_version=SHADER_SDK_VERSION):
        if backend == 'OpenGL':
            if isinstance(self.depth, DragonLights):
                self.use_depth(False)
            self.use_depth(True)
        else:
            self.use_depth(False)
            if backend != 'RenderDragon':
                self._failed('unknown backend: %s' % backend)
            elif self.dragon_writer is None:
                self._failed('ShaderSDK %s 未接入 Exposed 参数写入接口' % sdk_version)
            else:
                try:
                    camera = None
                    if sdk_version == '3.11':
                        camera = self.api.GetEngineCompFactory().CreateCamera(self.api.GetLevelId())
                    self.depth = DragonLights(sdk_version, self.dragon_writer, camera)
                except Exception as error:
                    self._failed(str(error))

    def use_depth(self, enabled):
        if enabled and self.depth is None:
            try:
                self.depth = DepthLights(self.api, self.material)
            except Exception as error:
                self._failed(str(error))
        elif not enabled and self.depth is not None:
            self.depth.clear()
            self.depth = None

    def _failed(self, reason):
        self.depth = None
        print('[jin_netease_lib] area lighting stopped: %s' % reason)
        if self.on_fallback:
            self.on_fallback(reason)

    def clear(self):
        if self.daylight is not None:
            self.daylight.reset()
        for actor in list(self.emitters):
            self._extinguish(actor)
        if self.depth is not None:
            self.depth.clear()
        self.lights = []
        self.pruned_at = None

    def active(self):
        return bool(self.lights or self.emitters or (self.depth and self.depth.enabled))

    def illuminate(self, actor, query, expires):
        if not self.limit or not self.light_query:
            return
        if actor not in self.emitters:
            query.Set(self.light_query, 1.)
        self.emitters[actor] = query, expires

    def _extinguish(self, actor):
        entry = self.emitters.pop(actor, None)
        if entry:
            entry[0].Set(self.light_query, 0.)

    def quality(self, index):
        self.limit = BUDGETS[index]
        self.clear()

    def stop(self, owner):
        self._extinguish(owner)
        self.lights = [light for light in self.lights if light.owner != owner]

    def add(self, profile, position, eye, now, owner=None, color=None):
        self._submit(profile, position, eye, now, owner, color, None)

    add_point = add

    def add_ray(self, profile, start, end, eye, now, width=.1, softness=.4, owner=None, color=None):
        delta = space.subtract(end, start)
        radius = width * .5
        beam = Beam(delta, sqrt(space.dot(delta, delta)), radius, radius, softness)
        self._submit(profile, start, eye, now, owner, color, beam)

    def add_spot(self, profile, origin, direction, eye, now, length, angle=40., softness=.4, owner=None, color=None):
        if not 0. < angle < 180.:
            raise ValueError('Expected full cone angle in (0, 180) degrees')
        beam = Beam(direction, length, 0., length * tan(radians(angle * .5)), softness)
        self._submit(profile, origin, eye, now, owner, color, beam)

    def _submit(self, profile, position, eye, now, owner, color, beam):
        if not self.limit or not eye:
            return
        radius = max(BASE_RADIUS, self.radius) * profile.scale
        if beam is not None:
            visible = beam.visible(position, eye)
        else:
            visible = in_range(position, eye, radius)
        if not visible:
            if owner is not None:
                self.lights = [light for light in self.lights if light.owner != owner]
            return
        if now != self.pruned_at:
            self.lights = [light for light in self.lights if now - light.updated < light.duration]
            self.pruned_at = now
        for index, light in enumerate(self.lights):
            if owner is not None and light.owner == owner:
                if (light.profile is profile and (light.beam is None) == (beam is None)
                        and light.tint == (profile.color if color is None else color)):
                    light.position, light.updated = position, now
                    light.radius = radius
                    if beam is not None:
                        light.beam = beam
                        if profile.flicker:
                            light.phase = position[0] * 1.7 + position[2] * 2.3
                else:
                    self.lights[index] = Light(profile, position, now, owner, self.radius, color, beam)
                    self._trim(eye)
                return
            if (beam is None and light.beam is None and owner is None and light.owner is None and profile is light.profile
                    and now - light.updated < profile.merge_seconds
                    and space.distance_sq(position, light.position) < profile.merge_radius ** 2):
                light.updated = now
                return
        self.lights.append(Light(profile, position, now, owner, self.radius, color, beam))
        self._trim(eye)

    def _trim(self, eye):
        used = sum(2 if light.beam else 1 for light in self.lights)
        while used > self.limit:
            weakest = min(self.lights, key=lambda light: light.priority(eye))
            self.lights.remove(weakest)
            used -= 2 if weakest.beam else 1

    def render(self, eye, now):
        if not eye:
            self.clear()
            return
        for actor, (query, expires) in list(self.emitters.items()):
            if expires <= now:
                self._extinguish(actor)
        self.lights = [light for light in self.lights if now - light.updated < light.duration
                       and light.visible(eye)]
        self.pruned_at = now
        for light in self.lights:
            light.grid = light.profile.grid or self.grid
        if self.depth is not None and self.lights and self.daylight is not None:
            self.daylight.update(self.lights, now)
        if self.depth is not None and not self.depth.render(self.lights, eye, now, self.volume):
            self._failed(self.depth.error)
