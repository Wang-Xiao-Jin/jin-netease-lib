# -*- coding: utf-8 -*-
import unittest
from test_physics import World as Scene, Actor, STEP
from jin_netease_lib import physics as px


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.scene = Scene()
        self.world = px.World(self.scene, 0, self.scene, px.Policy({}, 24))
        self.world.define('crate', px.Box((.5, 1., .5)), layer='prop')

    def create(self, name='box', pos=(.5, 3., .5)):
        self.scene.actors[name] = Actor(pos)
        return self.world.attach(name, 0, 'crate')

    def tick(self):
        self.world.before_step(STEP)
        self.world.after_step(STEP)

    def test_scope_and_lifecycle(self):
        b = self.create()
        self.world.configure(diagnostics=True)
        self.world.layer('prop').configure(gravity_enabled=False)
        b.configure(gravity_enabled=True)
        self.tick()
        self.assertEqual(b.explain('gravity_enabled')['source'], 'body')
        b.reset('gravity_enabled')
        self.tick()
        self.assertTrue(b.phys.disabled)
        self.assertEqual(self.world.get_statistics()['steps'], 2)
        self.world.layer('prop').reset('gravity_enabled')
        self.tick()
        self.assertFalse(b.phys.disabled)
        self.world.remove('box')
        self.assertRaises(RuntimeError, b.configure, sleep=False)

    def test_atomic_invalid_and_zero(self):
        b = self.create()
        self.assertRaises(ValueError, b.configure, sleep=False, restitution=2.)
        self.assertRaises(KeyError, b.configure, typo=True)
        b.configure(restitution=0, lock_rotation=(True, False, True))
        b.phys.spin = (3., 1., 2.)
        self.tick()
        self.assertTrue(b.options['sleep'])
        self.assertEqual(b.options['restitution'], 0)
        self.assertEqual(b.phys.spin, (0., 1., 0.))
        self.assertTrue(b.apply_impulse_at_center((0., 2., 0.)))
        self.assertEqual(b.phys.force, (0., 2., 0.))
