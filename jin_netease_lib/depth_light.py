# -*- coding: utf-8 -*-
from jin_netease_lib import space

MATERIAL = 'jin_depth_light'
STAGE_COUNT = 8
SLOTS = ('light0', 'light1', 'colors_radius')
CAPACITY = len(SLOTS) - 1
EMPTY = (0., 0., 0., 0.)
DRAGON_ROOTS = ('Terrain', 'Actor', 'Sky', 'EndSky')
SDK_VERSIONS = ('3.10', '3.11')
CAMERA_SLOTS = ('JinProjection', 'JinClip', 'JinRight', 'JinUp', 'JinBack')


def stage_names(material=MATERIAL):
    return tuple(material + '_v2_' + str(index) for index in range(STAGE_COUNT))


def vector(light, eye, gain, volume):
    red, green, blue = (int(63 * channel + 0.5) for channel in light.color)
    packed = red * 4096 + green * 64 + blue + int(gain * 63 + 0.5) * 262144
    return space.subtract(light.position, eye) + (light.radius,), float(packed), volume * light.volume_scale


def batches(lights, eye, now, volume):
    active = []
    for light in lights:
        gain = light.intensity(now)
        if light.beam is None:
            active.append((light, gain))
        elif gain > .001:
            beam = light.beam
            origin, packed, scatter = vector(light, eye, gain, volume)
            yield [origin[:3] + (-beam.length,), beam.axis + (beam.start,),
                   (packed, beam.inner, scatter, beam.end)]
    totals = [gain for light, gain in active]
    for index, (light, gain) in enumerate(active):
        for other in range(index):
            neighbor, strength = active[other]
            radius = min(light.radius, neighbor.radius)
            delta = space.subtract(light.position, neighbor.position)
            overlap = 1. - space.dot(delta, delta) / (radius * radius)
            if overlap > 0.:
                weight = overlap * overlap
                totals[index] += strength * weight
                totals[other] += gain * weight
    vectors = []
    for (light, gain), total in zip(active, totals):
        if gain <= .001:
            continue
        gain /= 1. + .9 * max(0., total - 1.)
        vectors.append(vector(light, eye, gain, volume))
    for offset in range(0, len(vectors), CAPACITY):
        batch = vectors[offset:offset + CAPACITY]
        padding = CAPACITY - len(batch)
        colors = tuple(item[1] for item in batch) + (0.,) * padding
        volumes = tuple(item[2] for item in batch) + (0.,) * padding
        yield [item[0] for item in batch] + [EMPTY] * padding + [colors + volumes]


def dragon_project(version):
    if version not in SDK_VERSIONS:
        raise ValueError('Unsupported ShaderSDK: %s' % version)
    return 'JinLight' + version.replace('.', '')


def dragon_slot(group, slot):
    return 'JinGroup%dVector%d' % (group, slot)


def camera_vectors(camera):
    projection = camera.GetProjectionMatrix()
    view = camera.GetViewMatrix()
    planes = camera.GetNearFarPlane()
    if not projection or not view or not planes:
        return None
    near, far = planes
    if not 0. < near < far or not projection[0][0] or not projection[1][1]:
        return None
    lens = (1. / projection[0][0], 1. / projection[1][1], projection[0][2], projection[1][2])
    clip = (near, far, float(projection[2][2] > 0.), 0.)
    return dict(zip(CAMERA_SLOTS, (lens, clip) + tuple(view[:3])))


class DragonLights(object):
    def __init__(self, version, write_properties, camera=None):
        project = dragon_project(version)
        self.camera = None
        if version == '3.11':
            if camera is None:
                raise ValueError('ShaderSDK 3.11: missing camera')
            self.camera = camera
            self.materials = (project + 'Post',)
        else:
            self.materials = tuple(project + root for root in DRAGON_ROOTS)
        self.write_properties = write_properties
        self.values = {}
        self.error = None

    @property
    def enabled(self):
        return bool(self.values)

    def _update(self, values):
        changes = dict((name, value) for name, value in values.items() if self.values.get(name) != value)
        changes.update((name, EMPTY) for name in self.values if name not in values)
        if changes:
            self.values.update(changes)
            if not self.write_properties(self.materials, changes):
                raise RuntimeError('ShaderSDK Exposed')
        self.values = values

    def clear(self):
        try:
            self._update({})
        except Exception as error:
            print('[jin_netease_lib] ShaderSDK cleanup failed: %s' % error)

    def render(self, lights, eye, now, volume):
        values = {}
        for group, batch in enumerate(batches(lights, eye, now, volume)):
            for slot, value in enumerate(batch):
                values[dragon_slot(group, slot)] = value
        try:
            if values and self.camera is not None:
                camera = camera_vectors(self.camera)
                if camera is None:
                    self._update({})
                    return True
                values.update(camera)
            self._update(values)
        except Exception as error:
            self.error = str(error)
            self.clear()
            return False
        return True


class DepthLights(object):
    def __init__(self, api, material=MATERIAL):
        self.stages = stage_names(material)
        self.component = api.GetEngineCompFactory().CreatePostProcess(api.GetLevelId())
        if not self.component:
            raise RuntimeError('CreatePostProcess')
        self.enabled = set()
        self.values = {}
        self.error = None

    def _write(self, name, values):
        if name not in self.enabled:
            if not self.component.SetEnableByName(name, True):
                raise RuntimeError('SetEnableByName %s' % name)
            self.enabled.add(name)
        for index, slot in enumerate(SLOTS):
            value = values[index]
            if self.values.get((name, slot)) != value:
                if not self.component.SetParameter(name, slot, list(value)):
                    raise RuntimeError('SetParameter %s/%s' % (name, slot))
                self.values[name, slot] = value

    def _disable(self, name):
        if not self.component.SetEnableByName(name, False):
            raise RuntimeError('disable')
        self.enabled.remove(name)
        for slot in SLOTS:
            self.values.pop((name, slot), None)

    def clear(self):
        for name in list(self.enabled):
            try:
                self._disable(name)
            except Exception as error:
                print('[jin_netease_lib] depth lighting cleanup failed: %s' % error)
                for slot in SLOTS:
                    try:
                        self.component.SetParameter(name, slot, list(EMPTY))
                    except Exception as reset_error:
                        print('[jin_netease_lib] failed to clear %s/%s: %s' % (name, slot, reset_error))
                self.enabled.discard(name)
        self.values.clear()

    def render(self, lights, eye, now, volume):
        used = set()
        try:
            for index, batch in enumerate(batches(lights, eye, now, volume)):
                name = self.stages[index]
                self._write(name, batch)
                used.add(name)
            for name in self.enabled - used:
                self._disable(name)
        except Exception as error:
            self.error = str(error)
            self.clear()
            return False
        return True
