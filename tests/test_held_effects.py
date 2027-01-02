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

    def test_native_graph_preserves_molang_and_resolves_descendants(self):
        from examples.particle_events import probe
        from tools.held_effects import NativeEffects
        from jin_netease_lib.held_effect import particle_index
        docs = probe()
        graph = NativeEffects(docs.values())
        root, child = 'jin_probe:drop', 'jin_probe:splash'
        effect = graph.bundle([root])
        self.assertEqual(set(effect), {root, child})
        self.assertEqual(effect[root], docs[root])
        self.assertTrue(particle_index(effect.values())[root]['native'])
        parts = effect[child]['particle_effect']['components']
        formula = parts['minecraft:particle_appearance_billboard']['size'][0]
        self.assertIn('math.max', formula)
        self.assertRaises(ValueError, point_motion, effect[root], rate=8, size=.1)
        graph.child(root, 'impact', child, 'particle_with_velocity')
        self.assertRaisesRegex(ValueError, 'manual', graph.bundle)
        graph.child(root, 'impact', child, 'emitter_bound', 'variable.alpha = 0.42;')
        graph.event(root, 'on_spawn', {'sequence': [{'randomize': [
            {'weight': 1, 'particle_effect': {'effect': child, 'type': 'emitter'}}]}]})
        graph.component(root, 'particle_lifetime_events', {'creation_event': 'on_spawn'})
        self.assertIn(child, graph.bundle([root]))
        graph.child(child, 'cycle', root)
        self.assertRaisesRegex(ValueError, 'Recursive', graph.bundle)
        self.assertRaisesRegex(ValueError, 'Missing child', NativeEffects([docs[root]]).bundle)
        graph = NativeEffects(docs.values()).collision(root, 'no_such_event')
        self.assertRaisesRegex(ValueError, 'Missing event', graph.bundle)

    def test_plume_transform_encodes_direction_and_birth_count(self):
        profile = Profile(15, .5, .048, plume=True)
        scale = profile.plume_scale(('qx', 'qy', 'qz', 'qage'))
        self.assertIn('math.min(8', scale[0])
        self.assertIn('math.atan2(qz, qy)', scale[1])
        for count in range(1, 9):
            for x in (-.52, 0., .52):
                packed = (4. * count + 2. + x) / 16.
                self.assertEqual(int(packed * 4), count)
                self.assertAlmostEqual(16. * packed - count * 4. - 2., x)
        self.assertIn('basis', profile.shaders()[0])
        self.assertNotIn('basis', Profile(15, .5, .048).shaders()[0])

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
