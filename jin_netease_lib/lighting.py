# -*- coding: utf-8 -*-
from math import sin

from jin_netease_lib import space
from jin_netease_lib.depth_light import MATERIAL, DepthLights, DragonLights

SHADER_SDK_VERSION = '3.10'
BASE_RADIUS = 5.
VOLUME_PERCENT = 25


class Profile(object):
    def __init__(self, radius, level, volume, duration, color, flicker=False, merge_radius=0., merge_seconds=0.):
        if radius <= 0 or duration <= 0 or not 0. <= level <= 1. or not 0. <= volume <= 1.:
            raise ValueError("Expected positive radius/duration and normalized level/volume")
        self.merge_radius = merge_radius
        self.merge_seconds = merge_seconds
        self.scale = radius / BASE_RADIUS
        self.level = level
        self.volume = volume
        self.duration = duration
        self.color = color
        self.flicker = flicker


BUDGETS = (0, 8, 16)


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
                cell = space.cell(light.position)
                column = cell[0], cell[2]
                if column not in self.tops:
                    self.tops[column] = self.blocks.GetTopBlockHeight(column)
                top = self.tops[column]
                if top is not None and top <= cell[1]:
                    light.exposure -= .6 * self.sun


class Light(object):
    def __init__(self, profile, position, now, owner, radius=BASE_RADIUS, color=None):
        self.level, self.duration, self.scale = profile.level, profile.duration, profile.scale
        self.volume_scale = profile.volume * 100. / VOLUME_PERCENT
        self.exposure = 1.
        self.phase = position[0] * 1.7 + position[2] * 2.3 if profile.flicker else None
        if color is None:
            color = profile.color
        self.radius = max(BASE_RADIUS, radius) * self.scale
        self.color = tuple(((color >> shift) & 255) / 255. for shift in (16, 8, 0))
        self.owner = owner
        self.profile = profile
        self.position = position
        self.updated = now

    def intensity(self, now):
        age = (now - self.updated) / self.duration
        hold = 0.65 if self.owner is not None else 0.25
        gain = self.level * self.exposure * fade((age - hold) / (1. - hold))
        if self.phase is not None:
            gain *= .94 + .04 * sin(18.7 * now + self.phase) + .02 * sin(31.1 * now - self.phase)
        return gain

    def priority(self, eye):
        return self.level * self.radius / (16. + space.distance_sq(eye, self.position))


class Lighting(object):
    def __init__(self, api, dragon_writer=None, daylight=None, light_query=None, material=MATERIAL):
        self.material = material
        self.light_query = light_query
        self.api = api
        self.daylight = daylight
        self.dragon_writer = dragon_writer
        self.lights = []
        self.emitters = {}
        self.depth = None
        self.on_fallback = None
        self.limit = BUDGETS[1]
        self.radius = BASE_RADIUS
        self.volume = VOLUME_PERCENT / 100.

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
        if not self.limit or not eye or space.distance_sq(eye, position) > (32 + self.radius * profile.scale) ** 2:
            return
        self.lights = [light for light in self.lights if now - light.updated < light.duration]
        for index, light in enumerate(self.lights):
            if owner is not None and light.owner == owner:
                if light.profile is profile and color is None:
                    light.position, light.updated = position, now
                else:
                    self.lights[index] = Light(profile, position, now, owner, self.radius, color)
                return
            if (owner is None and light.owner is None and profile is light.profile
                    and now - light.updated < profile.merge_seconds
                    and space.distance_sq(position, light.position) < profile.merge_radius ** 2):
                light.updated = now
                return
        self.lights.append(Light(profile, position, now, owner, self.radius, color))
        if len(self.lights) > self.limit:
            self.lights.remove(min(self.lights, key=lambda light: light.priority(eye)))

    def render(self, eye, now):
        if not eye:
            self.clear()
            return
        for actor, (query, expires) in list(self.emitters.items()):
            if expires <= now:
                self._extinguish(actor)
        self.lights = [light for light in self.lights if now - light.updated < light.duration
                       and space.distance_sq(eye, light.position) <= (32 + light.radius) ** 2]
        if self.depth is not None and self.lights and self.daylight is not None:
            self.daylight.update(self.lights, now)
        if self.depth is not None and not self.depth.render(self.lights, eye, now, self.volume):
            self._failed(self.depth.error)
