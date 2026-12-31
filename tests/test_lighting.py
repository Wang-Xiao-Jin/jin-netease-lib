# -*- coding: utf-8 -*-
import unittest

from jin_netease_lib import depth_light, lighting


class Engine(object):
    def __init__(self):
        self.enabled = set()
        self.values = {}
        self.time = 6000
        self.height = 0
        self.failed = False

    def GetEngineCompFactory(self):
        return self

    def GetLevelId(self):
        return 'level'

    def CreatePostProcess(self, level):
        return self

    def SetEnableByName(self, name, enabled):
        if enabled:
            self.enabled.add(name)
        else:
            self.enabled.discard(name)
        return True

    def SetParameter(self, name, key, value):
        if name not in self.enabled or self.failed:
            return False
        self.values[name, key] = value
        return True

    def GetTime(self):
        return self.time

    def GetTopBlockHeight(self, column):
        return self.height

    def GetCurrentDimension(self):
        return 0

    def Set(self, key, value):
        self.values[key] = value


class LightingTest(unittest.TestCase):
    eye = (10., 0., 2.)
    center = (11., 2., 3.)

    def setUp(self):
        self.api = Engine()
        self.scene = lighting.Lighting(self.api, material='demo_light', light_query='query.mod.lit')
        self.scene.select_backend('OpenGL')
        self.lamp = lighting.Profile(3., .7, .04, 1., 0xff6633)

    def test_motion_replacement_and_cleanup(self):
        name = depth_light.stage_names('demo_light')[0]
        self.scene.add(self.lamp, self.center, self.eye, 0., 'lamp')
        self.scene.illuminate('lamp', self.api, 1.)
        self.scene.render(self.eye, 0.)
        self.assertEqual(self.api.values[name, 'light0'], [1., 2., 1., 3.])
        self.assertEqual(self.api.values['query.mod.lit'], 1.)
        self.scene.add(self.lamp, self.eye, self.eye, .1, 'lamp')
        self.scene.render(self.eye, .1)
        self.assertEqual(self.api.values[name, 'light0'], [0., 0., 0., 3.])
        self.scene.add(lighting.Profile(2., .2, 0., .1, 0xffffff), self.eye, self.eye, .2, 'lamp')
        self.assertEqual(len(self.scene.lights), 1)
        self.assertEqual(self.scene.lights[0].radius, 2.)
        self.scene.stop('lamp')
        self.scene.render(self.eye, .3)
        self.assertFalse(self.api.enabled)
        self.assertFalse(self.scene.active())
        self.assertEqual(self.api.values['query.mod.lit'], 0.)

    def test_pair_scattering_and_transient_merge(self):
        flash = lighting.Profile(4., .7, .19, .2, 0xabcdef, merge_radius=1., merge_seconds=.08)
        self.scene.add(flash, self.center, self.eye, 0.)
        self.scene.add(flash, self.center, self.eye, .02)
        self.scene.add(self.lamp, self.eye, self.eye, .02, ('test', 1))
        self.scene.render(self.eye, .02)
        self.assertEqual(len(self.scene.lights), 2)
        self.assertEqual(self.api.values['demo_light_v2_0', 'colors_radius'][2:], [.19, .04])
        self.scene.render(self.eye, .25)
        self.assertEqual(self.api.values['demo_light_v2_0', 'light1'], [0.] * 4)
        self.scene.render(self.eye, 1.1)
        self.assertFalse(self.api.enabled)

    def test_ray_spot_retarget_and_expiry(self):
        stage = self.scene.depth.stages[0]
        self.scene.add_ray(self.lamp, self.center, (15., 2., 3.), self.eye, 0., width=.4, owner='torch')
        self.scene.render(self.eye, 0.)
        self.assertEqual(self.api.values[stage, 'light0'], [1., 2., 1., -4.])
        self.assertEqual(self.api.values[stage, 'light1'], [1., 0., 0., .2])
        self.assertEqual(self.api.values[stage, 'colors_radius'][3], .2)
        self.scene.add_spot(self.lamp, self.center, (0., 0., -3.), self.eye, .1, 8., 90., .25, 'torch')
        self.scene.render(self.eye, .1)
        self.assertEqual(len(self.scene.lights), 1)
        self.assertEqual(self.api.values[stage, 'light1'], [0., 0., -1., 0.])
        self.assertAlmostEqual(self.api.values[stage, 'colors_radius'][3], 8.)
        self.assertEqual(self.api.values[stage, 'colors_radius'][1], .75)
        self.scene.add_point(self.lamp, self.center, self.eye, .2, 'torch')
        self.scene.render(self.eye, .2)
        self.assertEqual(self.api.values[stage, 'light0'][3], 3.)
        self.assertEqual(self.api.values[stage, 'light1'], [0.] * 4)
        self.scene.render(self.eye, 1.3)
        self.assertFalse(self.scene.active())

    def test_segment_culling_budget_and_validation(self):
        self.scene.add_ray(self.lamp, (-80., 0., 2.), (80., 0., 2.), self.eye, 0., owner='span')
        self.scene.render(self.eye, 0.)
        self.assertEqual(len(self.api.enabled), 1)
        self.scene.add_ray(self.lamp, (-80., 0., 2.), (-70., 0., 2.), self.eye, .1, owner='span')
        self.scene.render(self.eye, .1)
        self.assertFalse(self.api.enabled)
        for slot in range(7):
            self.scene.add_spot(self.lamp, self.eye, (0., 0., 1.), self.eye, .2, 6., owner=slot)
        self.scene.add_point(self.lamp, self.eye, self.eye, .2, 'center')
        self.scene.render(self.eye, .2)
        self.assertEqual(len(self.api.enabled), 4)
        self.assertEqual(len(self.scene.lights), 4)
        self.assertRaises(ValueError, self.scene.add_ray, self.lamp, self.eye, self.eye, self.eye, 0.)
        for angle in (0., 180., float('nan')):
            self.assertRaises(ValueError, self.scene.add_spot, self.lamp, self.eye, self.center, self.eye, 0., 6., angle)
        self.assertRaises(ValueError, self.scene.add_spot, self.lamp, self.eye, (0., 0., 0.), self.eye, 0., 6.)
        self.assertRaises(ValueError, self.scene.add_ray, self.lamp, self.eye, self.center, self.eye, 0., -1.)

    def test_default_grid_uses_32_pixels_per_block(self):
        self.assertEqual(lighting.PixelGrid().pixels, 32)
        self.scene.set_pixel_grid()
        self.assertEqual((self.scene.grid.pixels, self.scene.grid.sizing, self.scene.grid.anchor),
                         (32, 'per_block', 'world'))
        self.scene.add_point(self.lamp, self.center, self.eye, 0., 'grid')
        self.scene.render(self.eye, 0.)
        stage = self.scene.depth.stages[0]
        self.assertEqual(int(self.api.values[stage, 'colors_radius'][2]) >> 18, 42)

    def test_grid_alignment_resolution_and_smoothing(self):
        stage = self.scene.depth.stages[0]
        center = (10.03125, -.03125, 3.)
        self.scene.set_pixel_grid(16)
        self.scene.add_point(self.lamp, center, self.eye, 0., 'grid')
        self.scene.render(self.eye, 0.)
        self.assertEqual(self.api.values[stage, 'light0'], [0., -.0625, 1., 3.])
        word = int(self.api.values[stage, 'colors_radius'][2])
        self.assertEqual((word >> 18, word & 4095), (34, 0x880))
        self.scene.set_pixel_grid(16, smooth=True)
        self.scene.render(self.eye, .1)
        self.assertEqual(int(self.api.values[stage, 'colors_radius'][2]) >> 18, 35)
        self.scene.set_pixel_grid(16, sizing='fixed', anchor='light')
        self.scene.render(self.eye, .2)
        self.assertEqual(self.api.values[stage, 'light0'], [.03125, -.03125, 1., 3.])
        self.assertEqual(int(self.api.values[stage, 'colors_radius'][2]) >> 18, 36)
        self.scene.set_pixel_grid(0)
        self.scene.render(self.eye, .3)
        self.assertEqual(self.api.values[stage, 'colors_radius'][2], .04)

    def test_profile_override_beam_grid_and_exact_packing(self):
        grid = lighting.PixelGrid(16, sizing='fixed', anchor='world', smooth=True)
        profile = lighting.Profile(3., 1., .5, 1., 0xffffff, grid=grid)
        self.scene.set_pixel_grid(8, anchor='light')
        self.scene.add_ray(profile, (10.125, 0., 2.), (14.125, 0., 2.), self.eye, 0., owner='ray')
        self.scene.add_spot(self.lamp, self.center, (0., -1., 0.), self.eye, 0., 5., owner='spot')
        self.scene.render(self.eye, 0.)
        stages = self.scene.depth.stages
        self.assertEqual(self.api.values[stages[0], 'light0'], [0., 0., 0., -4.])
        self.assertEqual(int(self.api.values[stages[0], 'colors_radius'][2]) >> 18, 39)
        self.assertEqual(int(self.api.values[stages[1], 'colors_radius'][2]) >> 18, 24)
        for pixels in lighting.PixelGrid.RESOLUTIONS:
            grid = lighting.PixelGrid(pixels, sizing='fixed', smooth=True)
            origin, packed = grid.encode(self.scene.lights[0], self.eye, 4.)
            self.assertLessEqual(packed, 16777215)
            self.assertEqual(int(packed), packed)
        self.assertRaises(ValueError, lighting.PixelGrid, 3)
        self.assertRaises(ValueError, lighting.PixelGrid, anchor='screen')
        self.assertRaises(ValueError, lighting.PixelGrid, sizing='bad')

    def test_steady_cache_tracks_inputs_fade_and_cleanup(self):
        depth = self.scene.depth
        stage = depth.stages[0]
        self.scene.add(self.lamp, self.center, self.eye, 0., 'steady')
        self.scene.render(self.eye, 0.)
        first = depth.steady
        self.assertIsNotNone(first)
        self.scene.render(self.eye, .1)
        self.assertIs(first, depth.steady)
        self.scene.render(self.center, .2)
        self.assertEqual(self.api.values[stage, 'light0'][:3], [0., 0., 0.])
        self.scene.volume = 0.
        self.scene.render(self.center, .3)
        self.assertEqual(self.api.values[stage, 'colors_radius'][2], 0.)
        peak = self.api.values[stage, 'colors_radius'][0]
        self.scene.lights[0].exposure = .5
        self.scene.render(self.center, .4)
        self.assertLess(self.api.values[stage, 'colors_radius'][0], peak)
        self.scene.render(self.center, .9)
        self.assertIsNone(depth.steady)
        self.assertLess(self.api.values[stage, 'colors_radius'][0], peak / 2.)
        self.scene.render(self.center, 1.)
        self.assertFalse(self.api.enabled)
        self.scene.add(self.lamp, self.center, self.eye, 1., 'steady')
        self.scene.render(self.eye, 1.)
        self.scene.clear()
        self.assertIsNone(depth.steady)
        self.assertFalse(self.api.enabled)

    def test_reuse_moving_beams_and_expire_once_per_frame(self):
        self.scene.add_ray(self.lamp, self.center, self.eye, self.eye, 0., owner='source')
        active = self.scene.lights[0]
        self.scene.add_point(self.lamp, self.eye, self.eye, 0., owner='temporary')
        self.scene.add_spot(self.lamp, self.eye, (0., 2., 0.), self.eye, .1, 5., owner='source')
        self.assertIs(self.scene.lights[0], active)
        self.scene.render(self.eye, .1)
        self.assertIsNone(self.scene.depth.steady)
        self.scene.add_spot(self.lamp, self.eye, (0., 0., 1.), self.eye, 1., 7., owner='source')
        self.assertEqual(self.scene.lights, [active])
        self.scene.render(self.eye, 1.)
        stage = self.scene.depth.stages[0]
        self.assertEqual(self.api.values[stage, 'light1'], [0., 0., 1., 0.])
        self.assertEqual(self.api.values[stage, 'light0'][3], -7.)
        self.assertEqual(self.api.enabled, set([stage]))

    def test_daylight_and_max_budget(self):
        self.scene.daylight = lighting.Daylight(self.api, self.api, self.api)
        self.scene.quality(2)
        for index in range(17):
            self.scene.add(self.lamp, self.center, self.eye, 0., ('lamp', index))
        self.scene.render(self.eye, 0.)
        self.assertEqual(self.api.enabled, set(depth_light.stage_names('demo_light')))
        self.assertAlmostEqual(self.scene.lights[0].exposure, .4)
        self.api.height = 4
        self.scene.render(self.eye, .3)
        self.assertEqual(self.scene.lights[0].exposure, 1.)
        self.scene.render(None, .4)
        self.assertFalse(self.api.enabled)

    def test_failed_write_cleans_all_stages_and_reports(self):
        self.api.failed = True
        errors = []
        self.scene.on_fallback = errors.append
        self.scene.add(self.lamp, self.center, self.eye, 0.)
        self.scene.render(self.eye, 0.)
        self.assertIn('SetParameter', errors[0])
        self.assertFalse(self.api.enabled)
        self.assertIsNone(self.scene.depth)

    def test_dragon_requires_host_and_does_not_load_opengl(self):
        errors = []
        self.scene.on_fallback = errors.append
        self.scene.select_backend('RenderDragon')
        self.assertIn('Exposed', errors[0])
        self.assertIsNone(self.scene.depth)
        self.assertFalse(self.api.enabled)
