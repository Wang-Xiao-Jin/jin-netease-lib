import math
try:
    from time import perf_counter as clock
except ImportError:
    from time import clock
from jin_netease_lib.lighting import Daylight, Lighting, Profile


class LightBenchmark(object):
    def __init__(self, api, system, material='jin_depth_light'):
        self.api = api
        self.flamegraph = None
        self.host = system
        factory = api.GetEngineCompFactory()
        level = api.GetLevelId()
        self.camera = factory.CreateCamera(level)
        self.game = factory.CreateGame(level)
        self.eye = self.camera.GetPosition()
        self.forward = self.camera.GetForward()
        if not self.eye or not self.forward:
            raise RuntimeError('Wait for a stable in-world camera before starting')
        self.side = (-self.forward[2], 0., self.forward[0])
        daylight = Daylight(factory.CreateTime(level), factory.CreateBlockInfo(level), self.game)
        self.scene = Lighting(api, daylight=daylight, material=material)
        self.scene.quality(2)
        self.scene.select_backend('OpenGL')
        self.profile = Profile(5., .85, .12, 300., 0xffb750)
        series = ['off', 'point1', 'point2', 'point4', 'point8', 'point16', 'off',
                  'static8', 'static16', 'ray1', 'ray4', 'ray8', 'off', 'spot1', 'spot4', 'spot8', 'mixed']
        self.cases = ['warm'] + series + ['off'] + list(reversed(series))
        self.results = []
        self.index = -1
        self.error = None
        self.last = None
        self.done = False
        self.started = False
        self.samples = {}
        self.event = (api.GetEngineNamespace(), api.GetEngineSystemName(), 'GameRenderTickEvent', self, self.tick)

    def start(self, flamegraph=None):
        if self.started or self.done or self.scene.depth is None:
            raise RuntimeError('A fresh OpenGL benchmark is required')
        if flamegraph is not None:
            if not flamegraph.endswith('.svg'):
                raise ValueError('Expected a new .svg filename for the client profiler')
            if not self.api.StartProfile():
                raise RuntimeError('Client StartProfile failed')
            self.flamegraph = flamegraph
        try:
            self.host.ListenForEvent(*self.event)
            self.started = True
        except Exception:
            self.close()
            raise

    def close(self):
        if not self.done:
            self.done = True
            try:
                self.scene.clear()
                if self.started:
                    self.host.UnListenForEvent(*self.event)
            finally:
                if self.flamegraph and not self.api.StopProfile(self.flamegraph):
                    self.error = self.error or 'Client StopProfile failed'

    def tick(self, args=None):
        try:
            self.step()
        except Exception as error:
            self.error = repr(error)
            self.close()

    def point(self, along, side, height):
        return tuple(self.eye[axis] + self.forward[axis] * along + self.side[axis] * side
                     + (height if axis == 1 else 0.) for axis in range(3))

    def layout(self, stamp):
        shift = 0. if self.kind == 'static' else .6 * math.sin(2.4 * stamp)
        calls = []
        for slot, kind in enumerate(self.layout_types):
            side = shift + ((slot % 4 - 1.5) * .74 if self.count > 1 else 0.)
            along = 3. + slot // 4 * .6
            if kind == 'ray':
                height = (slot % 4 - 1.5) * .35
                calls.append((self.scene.add_ray, (self.profile, self.point(along, -2. + shift, height),
                              self.point(along, 2. + shift, height), self.eye, stamp, .12, .4, slot)))
            elif kind == 'spot':
                calls.append((self.scene.add_spot, (self.profile, self.point(along, side, 1.6),
                              (0., -1., 0.), self.eye, stamp, 6., 36., .35, slot)))
            else:
                calls.append((self.scene.add_point, (self.profile, self.point(along, side, 0.), self.eye, stamp, slot)))
        return calls

    def step(self):
        stamp = clock()
        if self.camera.GetPosition() != self.eye or self.camera.GetForward() != self.forward:
            raise ValueError('camera changed')
        if self.last is None or stamp - self.begin >= 3.6:
            if self.index >= 0:
                self.results.append((self.case, self.interval, self.work, len(self.scene.depth.enabled),
                                     self.game.GetFps(), self.scene.daylight.sun))
                self.scene.clear()
                if self.scene.active():
                    raise ValueError('cleanup failed')
            self.index += 1
            if self.index >= len(self.cases):
                self.close()
                return
            self.case = self.cases[self.index]
            self.kind = self.case.rstrip('0123456789')
            if self.case == 'mixed':
                self.layout_types = ['point'] * 4 + ['ray'] * 2 + ['spot'] * 2
            else:
                self.layout_types = [self.kind] * int(self.case[len(self.kind):] or 0)
            self.count = len(self.layout_types)
            self.stages = (sum(2 if kind in ('ray', 'spot') else 1 for kind in self.layout_types) + 1) // 2
            self.begin = stamp
            self.interval = []
            self.work = []
        calls = self.layout(stamp) if self.kind != 'static' or not self.scene.lights else []
        before = clock()
        if self.count:
            for func, params in calls:
                func(*params)
            self.scene.render(self.eye, stamp)
        cost = clock() - before
        depth = self.scene.depth
        if not depth or len(depth.enabled) != self.stages:
            raise ValueError('stage count mismatch: ' + self.case)
        if self.count and self.kind not in self.samples and stamp - self.begin > .45:
            self.samples[self.kind] = [depth.component.GetParameter(depth.stages[0], slot)
                                       for slot in ('light0', 'light1', 'colors_radius')]
        if stamp - self.begin >= 1.:
            self.interval.append((stamp - self.last) * 1000.)
            self.work.append(cost * 1000.)
        self.last = stamp

    def summary(self):
        if self.error or not self.done:
            raise RuntimeError(self.error or 'Still running')
        if self.flamegraph:
            print('Profiled pass: %s. Run without profiling for frame timings.' % self.flamegraph)
            return
        print('case passes frames fps interval95_ms submit50_ms submit95_ms over25ms')
        for case in sorted(set(entry[0] for entry in self.results)):
            selected = [entry for entry in self.results if entry[0] == case]
            dt = sorted(item for entry in selected for item in entry[1])
            work = sorted(item for entry in selected for item in entry[2])
            if dt:
                print('%s %d %d %.2f %.2f %.3f %.3f %d' % (
                    case, selected[0][3], len(dt), 1000. * len(dt) / sum(dt), dt[int(len(dt) * .95)],
                    work[len(work) // 2], work[int(len(work) * .95)], sum(item > 25. for item in dt)))
