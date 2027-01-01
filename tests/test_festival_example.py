# -*- coding: utf-8 -*-
import unittest

from examples import festival
from jin_netease_lib import physics as px
from jin_netease_lib.lighting import Lighting
from test_lighting import Engine
from test_physics import Actor, STEP, World


class FestivalExampleTest(unittest.TestCase):
    def test_crate_lifecycle(self):
        scene = World()
        world = px.World(scene, 0, scene, px.Policy({}, 24))
        festival.define_crate(world)
        scene.actors['crate'] = Actor((.5, 3., .5))
        body = festival.attach_crate(world, 'crate', 0)
        self.assertTrue(festival.launch(body))
        world.before_step(STEP)
        world.after_step(STEP)
        world.removed('crate')
        self.assertNotIn('crate', world.props)

    def test_light_owner_and_expiry(self):
        engine = Engine()
        scene = Lighting(engine)
        scene.select_backend('OpenGL')
        eye = (0., 1., 0.)
        festival.follow(scene, 7, (1., 1., 0.), eye, 1.)
        festival.follow(scene, 7, (2., 1., 0.), eye, 1.1)
        self.assertEqual(len(scene.lights), 1)
        festival.burst(scene, (3., 1., 0.), eye, 1.1, 0x3388ff)
        festival.follow(scene, 7, None, eye, 1.1)
        scene.render(eye, 1.12)
        self.assertTrue(engine.enabled)
        self.assertEqual(len(scene.lights), 1)
        scene.render(eye, 2.)
        self.assertFalse(scene.lights)
        scene.clear()
        self.assertFalse(engine.enabled)
