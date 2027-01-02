import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from tools import dragon_hand
from tools.held_effects import Profile, attach, locator_controller, point_motion


class BuilderTest(unittest.TestCase):
    def test_two_profiles_and_invalid_input(self):
        sparks = Profile(10, .75, .02, batch=3, acceleration=(0, -6.4), spread=(2, 1),
                         min_lifetime=.35, drag=2.2, additive=True)
        self.assertEqual(sparks.count, 24)
        material, files = sparks.resources('test_spark')
        self.assertEqual(next(iter(material.values()))['blendDst'], 'One')
        self.assertIn('exp(-2.2', files['shaders/glsl/test_spark.vertex'])
        self.assertRaises(ValueError, Profile, 0, .5, 1)
        self.assertRaises(ValueError, Profile, 10, .5, 1, batch=100)
        self.assertRaises(ValueError, Profile, 10, .5, 1, min_lifetime=1)
        self.assertRaises(ValueError, sparks.resources, '../unsafe')
        self.assertEqual(Profile(15, .5, .048).count, 8)

    def test_point_motion_requires_explicit_burst_cadence_and_rejects_collision(self):
        parts = {'emitter_shape_point': {'direction': ['math.random(-1,1)', 1, 0]},
                 'emitter_rate_instant': {'num_particles': 3},
                 'particle_lifetime_expression': {'max_lifetime': 'math.random(0.35,0.75)'},
                 'particle_initial_speed': 'math.random(1.6, 2.88)',
                 'particle_motion_dynamic': {'linear_acceleration': [0,-6.4,0]}}
        doc = {'particle_effect': {'components': parts, 'description': {
            'basic_render_parameters': {'material': 'particles_add'}}}}
        self.assertRaises(ValueError, point_motion, doc, size=.02)
        self.assertRaises(ValueError, point_motion, doc, size=.02, rate=8)
        parts['emitter_local_space'] = dict(position=True, rotation=True)
        self.assertRaises(ValueError, point_motion, doc, size=.02)
        profile = point_motion(doc, size=.02, rate=8)
        self.assertEqual((profile.count, profile.acceleration, profile.radial), (18, (0,-6.4), (1.6,2.88)))
        self.assertIn('ray.xy', profile.shaders()[0])
        parts['particle_motion_collision'] = {}
        self.assertRaises(ValueError, point_motion, doc, size=.02, rate=8)

    def test_dragon_probe_is_isolated_and_filtered(self):
        with TemporaryDirectory() as base:
            folder = Path(base) / 'probe'
            manifest = dragon_hand.build(folder, 'demo:wick')
            try:
                name, = json.loads(manifest.read_text())['SurfaceShader']['CSS']
                code = (folder / 'CSS' / name).read_text()
                self.assertIn('getItemType() == str_hash("demo:wick")', code)
                self.assertIn('Exposed: "JinHandTime"', code)
                self.assertNotIn('JinHandTime', dragon_hand.shader('demo:wick', True))
                self.assertRaises(FileExistsError, dragon_hand.build, folder, 'demo:wick')
                self.assertRaises(ValueError, dragon_hand.shader, 'bad"')
            finally:
                (folder / 'CSS/jinhand.dragonsurf').unlink()
                manifest.unlink()
                (folder / 'CSS').rmdir()
                (folder / 'textures').rmdir()
                folder.rmdir()

    def test_chain_and_guard(self):
        mesh = {'description': {}, 'bones': [{'name':'arm', 'cubes':[{}]},
                {'name':'tip', 'parent':'arm', 'pivot':[0,1,2]}, {'name':'lid'}]}
        profile = Profile(10, .4, .1)
        shape = profile.geometry(mesh, 'geometry.obj', 'tip')
        self.assertEqual([b['name'] for b in shape['bones']], ['arm','tip'])
        self.assertNotIn('cubes', shape['bones'][0])
        self.assertEqual(len(shape['bones'][1]['cubes']), 4)
        self.assertEqual(shape['description']['texture_width'], 16)
        self.assertNotIn('cubes', mesh['bones'][1])
        mesh['bones'][0]['parent'] = 'tip'
        self.assertRaises(ValueError, profile.geometry, mesh, 'geometry.obj', 'tip')
        desc = dict(materials={}, textures={}, geometry={}, render_controllers=[])
        args = (desc, 'flame', 'gpu', 'texture', 'geometry.obj', 'controller.render.hand', 'q.test')
        self.assertEqual(attach(*args)['textures'], ['Texture.flame'])
        self.assertRaises(ValueError, attach, *args)
        states = locator_controller('spark', 'tip', 'q.test')['states']
        self.assertEqual(states['burning']['transitions'], [{'idle': '!(q.test)'}])
