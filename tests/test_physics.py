# -*- coding: utf-8 -*-
"""Run on CPython 2.7 or 3.x without a game installation."""
import unittest

from netease_physics import space
from netease_physics.geometry import Box
from netease_physics.model import Shape, Policy
from netease_physics.picking import ray_parts
from netease_physics.placement import PlacementBox, fit_face
from netease_physics.runtime import Physics
from netease_physics.sweep import ZERO, cast, Terrain

I = (0., 0., 0., 1.)
STEP = {'dimensionId': 0, 'deltaTime': .05}


class Actor(object):
    def __init__(self, pos):
        self.pos = pos
        self.velocity = self.spin = ZERO
        self.rotation = I
        self.sleep = self.disabled = False
        self.mass = 1.
        self.parts = []

    def GetFootPos(self):
        return self.pos

    def GetQuaternion(self):
        return self.rotation

    def GetLinearVelocity(self):
        return self.velocity

    def SetLinearVelocity(self, value):
        self.velocity = value
        return True

    def GetAngularVelocity(self):
        return self.spin

    def SetAngularVelocity(self, value):
        self.spin = value
        return True

    def GetMass(self):
        return self.mass

    def SetMass(self, mass):
        self.mass = mass
        return True

    def SetCMassLocalPose(self, center):
        self.center = center
        return True

    def SetMaxAngularVelocity(self, value):
        self.limit = value

    def CreatePxActor(self):
        return True

    def AddBoxTrigger(self, center, x, y, z):
        self.parts.append((center, (x, y, z)))
        return True

    def IsSleeping(self):
        return self.sleep

    def PutToSleep(self):
        self.sleep = True
        return True

    def WakeUp(self):
        self.sleep = False

    def SetActorFlag(self, flag, value):
        self.disabled = value
        return True

    def AddForce(self, value, mode):
        self.force = value
        return True


class World(object):
    class PxActorFlag(object):
        eDISABLE_GRAVITY = 1

    class PxForceMode(object):
        eIMPULSE = 2

    def __init__(self):
        self.actors = {}
        self.solid = set()
        self.blocks = self

    def CreateBlockInfo(self, level):
        return self

    def CreateGame(self, level):
        return self

    def CreatePos(self, actor):
        return self.actors[actor]

    def CreatePhysx(self, actor):
        return self.actors[actor]

    def GetBlockCollision(self, cell, *args):
        end = space.add(cell, (1, 1, 1)) if cell in self.solid else cell
        return {'min': cell, 'max': end}

    def GetEntitiesInSquareArea(self, source, low, high, dim):
        return list(self.actors)


class TestPhysics(unittest.TestCase):
    def setUp(self):
        self.world = World()
        self.shape = Shape((.5, 1., .5))
        self.policy = Policy({'crate': self.shape}, gravity=24.)
        self.engine = Physics(self.world, 0, self.world, self.policy)

    def body(self, key, y):
        self.world.actors[key] = Actor((.5, y, .5))
        return self.engine.add(key, 'crate', 0)

    def test_reject_invalid_dimensions(self):
        for size in [(1, 0, 1), (float('nan'), 1, 1), (1, 1)]:
            self.assertRaises(ValueError, Shape, size)
        self.assertRaises(ValueError, Shape, (1, 1, 1), parts=[])

    def test_trigger_and_mass(self):
        body = self.body('one', 0)
        self.assertEqual(tuple(body.phys.parts), self.shape.parts)
        self.assertAlmostEqual(body.phys.mass, 2.5)
        self.assertEqual(body.phys.center, (0., .5, 0.))
        self.assertRaises(ValueError, self.engine.add, 'one', 'crate', 0)

    def test_stack_in_both_orders(self):
        self.world.solid.add((0, -1, 0))
        for names in [('upper', 'base'), ('base', 'upper')]:
            for key in names:
                self.body(key, 1 if key == 'upper' else 0)
            self.engine.before(STEP)
            for body in self.engine.props.values():
                # Apply the same gravity that the frame predicted.
                velocity = space.add(body.phys.velocity, (0., -1.2, 0.))
                self.assertAlmostEqual(velocity[1], 0., places=6)
                body.phys.velocity = velocity
            self.engine.after(STEP)
            self.engine.removed('base')
            del self.world.actors['base']
            self.engine.before(STEP)
            self.assertAlmostEqual(self.world.actors['upper'].velocity[1], 0.)
            self.engine.after(STEP)
            self.engine.removed('upper')
            self.world.actors.clear()

    def test_sleep_wake_after_support_changes(self):
        self.world.solid.add((0, -1, 0))
        body = self.body('base', 0)
        self.engine.rest.park(body, body.phys.pos, I)
        self.assertTrue(body.parked and body.phys.disabled)
        self.world.solid.clear()
        self.engine.rest.changed(0, (0, -1, 0))
        self.assertFalse(body.parked or body.phys.disabled or body.phys.sleep)
        self.assertFalse(self.engine.rest.buckets)

    def test_no_replay_of_deferred_impulse(self):
        body = self.body('one', 0)
        self.assertTrue(body.impulse(self.engine, (2., 0., 0.)))
        self.assertEqual(body.phys.force, (5., 0., 0.))
        self.engine.before({'dimensionId': 0, 'deltaTime': 0.})
        self.assertEqual(body.take_pending(), (2., 0., 0.))
        self.assertEqual(body.take_pending(), ZERO)

    def test_sweep_needs_common_time(self):
        box = Box(ZERO, (.1, .1, .1))
        target = Box((.3, .8, 0.), box.half)
        self.assertIsNone(cast(box, target, (1., 1., 0.)))
        self.assertAlmostEqual(cast(box, target, (.3, .8, 0.))[0], .75)

    def test_fast_sweep(self):
        self.world.solid.add((6, 0, 0))
        box = Box((0., .5, .5), (.1, .1, .1))
        self.assertFalse(Terrain(self.world, 0).clear(box, (20., 0., 0.)))

    def test_ray_rotated_body_and_hollow_center(self):
        ray = ((.75, 0., -3.), (0., 0., 1.), 5.)
        turned = (0., 0., -(.5 ** .5), .5 ** .5)
        self.assertIsNone(ray_parts(ray, [('a', ZERO, I, self.shape.parts)]))
        self.assertEqual(ray_parts(ray, [('a', ZERO, turned, self.shape.parts)])[0], 'a')
        rails = [((x, .5, 0), (.1, .5, .1)) for x in (-.4, .4)]
        self.assertIsNone(ray_parts(((0., .5, -3.), (0., 0., 1.), 5.), [('a', ZERO, I, rails)]))

    def test_corner_and_no_space(self):
        face = (0, 0, 0)
        self.world.solid.update([face, (1, -1, 0), (1, 0, -1)])
        point = (1., .04, .02)
        def make(hit):
            return PlacementBox(space.add(hit, (.251, 0., 0.)), (.25,) * 3)
        for dim in (None, 0):
            result = fit_face(self.world, dim, face, point, (1, 0, 0), make(point), make, bool)
            self.assertEqual(result.center, (1.251, .25, .25))
        self.world.solid.add((1, 0, 0))
        self.assertIsNone(fit_face(self.world, 0, face, point, (1, 0, 0), make(point), make, bool))


if __name__ == '__main__':
    unittest.main()
