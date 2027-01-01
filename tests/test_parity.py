import math
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from jin_netease_lib import physics as px
from jin_netease_lib.geometry import Box

ZERO = (0., 0., 0.)
HALF = (.5, .5, .5)


class FieldTests(unittest.TestCase):
    def test_curves_and_wall_cache(self):
        calls = []
        def face(cell, inward):
            calls.append((cell, inward))
            return cell[0] == -1
        field = px.BlastField(ZERO, 1.2, 1., face)
        self.assertEqual(field.range, 3.5)
        self.assertAlmostEqual(field.impulse((3., 0., 0.), HALF)[0], .072)
        self.assertFalse(calls)
        self.assertAlmostEqual(field.impulse((0., 1., 0.), HALF)[1], .31 * 1.21)
        self.assertAlmostEqual(field.focus(ZERO, HALF, (1., 0., 0.))[0], 1.075)
        self.assertEqual(len(calls), 4)
        self.assertIn(((-1, 0, 0), (1, 0, 0)), calls)
        self.assertEqual(field.spin(ZERO), ZERO)
        self.assertAlmostEqual(field.spin((1., 0., 0.))[2], -10.8)
        self.assertAlmostEqual(px.BlastField(ZERO, 3.).radial, .23)
        self.assertAlmostEqual(px.BlastField(ZERO, 20.).lift, 1.2)

    def test_world_filter_and_units(self):
        world = Mock()
        world.props = {key: SimpleNamespace(actor=key, dimension=key % 2, kind='crate', impulse=Mock(return_value=True),
                                           phys=Mock()) for key in range(5)}
        world.policy.fixed.side_effect = lambda body: body.actor == 2
        world.policy.rotation.return_value = (0., 0., 0., 1.)
        world.policy.shapes = {'crate': px.Shape((1., 1., 1.))}
        world.pos.side_effect = lambda key: (key + 1., 0., 0.)
        body = world.props[0]
        body.phys.GetAngularVelocity.return_value = ZERO
        body.phys.SetAngularVelocity.return_value = False
        result = px.BlastField(ZERO, 1.2).apply(world, 0, upward=0., spin_scale=1.)
        self.assertEqual(result, ([0], [0]))
        self.assertAlmostEqual(body.impulse.call_args.args[1][0], 1.44)
        self.assertAlmostEqual(body.phys.SetAngularVelocity.call_args.args[0][2], math.radians(-216))
        for key in range(1, 5):
            world.props[key].impulse.assert_not_called()

    def test_relative_and_rotating_sweeps(self):
        left, right = Box(ZERO, HALF), Box((5., 0., 0.), HALF)
        result = px.moving_cast([left], [right], ZERO, (3., 0., 0.), ZERO, right.center, (-2., 0., 0.))
        self.assertAlmostEqual(result[0], .8)
        self.assertIsNone(px.moving_cast([left], [right], ZERO, (3., 0., 0.), ZERO, right.center, (3., 0., 0.)))
        rod = Box(ZERO, (2., .05, .05))
        target = Box((0., 1.7, 0.), (.1, .1, .1))
        result = px.moving_cast([rod], [target], ZERO, ZERO, (0., 0., math.pi), target.center)
        self.assertTrue(.4 < result[0] < .51)
        other = px.moving_cast([target], [rod], target.center, ZERO, ZERO, ZERO, ZERO, (0., 0., math.pi))
        self.assertAlmostEqual(result[0], other[0])
