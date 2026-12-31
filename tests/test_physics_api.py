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

    def test_one_way_order_and_independent_ray_mask(self):
        self.world.define('wall', px.Box((.5, 1., .5)), layer='passive')
        self.world.pair('passive', 'prop', px.B_ONLY)
        self.scene.actors['target'] = Actor((1., 3., .5))
        target = self.world.attach('target', 0, 'wall')
        source = self.create()
        source.phys.velocity = (2., 0., 0.)
        source.configure(query_mask=px.PICK)
        self.tick()
        self.assertEqual(source.phys.velocity[0], 0.)
        self.assertEqual(target.phys.velocity[0], 0.)
        self.assertFalse(hasattr(target.phys, 'force'))
        ray = ((0., 3.5, .5), (1., 0., 0.), 3.)
        self.assertEqual(self.world.raycast(ray, 0, px.PICK)[0], 'box')
        self.assertEqual(self.world.raycast(ray, 0, px.ATTACK)[0], 'target')
        self.assertRaises(ValueError, self.world.pair, 'prop', 'player', px.BOTH)

    def test_sensor_begin_stay_end_no_push(self):
        a = self.create()
        b = self.create('other', (1., 3., .5))
        a.phys.velocity = (2., 0., 0.)
        events = []
        self.world.pair('prop', 'prop', px.SENSOR, px.BEGIN | px.STAY | px.END)
        self.world.on_contact(lambda event, first, second: events.append(event))
        self.tick()
        self.tick()
        self.world.pair('prop', 'prop', px.IGNORE)
        self.tick()
        self.assertEqual(events, [px.BEGIN, px.STAY, px.END])
        self.assertEqual(a.phys.velocity[0], 2.)
        self.assertFalse(hasattr(b.phys, 'force'))
