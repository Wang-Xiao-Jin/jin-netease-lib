import unittest
from unittest.mock import Mock

from jin_netease_lib import held_effect as h


class RoutingTest(unittest.TestCase):
    def setUp(self):
        self.fx = h.Effect('mod:fire', (1, -2, 3), gpu='query.mod.gpu', locator='query.mod.loc',
                           flight=h.Flight('variable.scale', -.2, 1.), dynamic='mod:spark',
                           projection=((1., 0., 1.), 5., -.2, 70.), manual='mod:puff',
                           projected_effect='mod:world')
        self.p, self.f, self.c = Mock(), Mock(), Mock()
        self.q = self.f.CreateQueryVariable.return_value
        self.e = h.HandEmitter(self.fx, self.p, self.f, 'abc', self.c, Mock(return_value=[]))
        self.p.CreateBindEntityNew.return_value = 41
        self.c.GetForward.return_value = (0, 0, 1)
        self.c.GetPosition.return_value = (1, 2, 3)
        self.c.GetCameraRot.return_value = (20, -20)
        self.c.GetFov.return_value = 70
        self.f.CreateActorRender.return_value.GetQueryableBoneOrientation.return_value = (
            (1,0,0,0), (0,1,0,0), (0,0,1,0), (0,0,64,1))

    def test_capability_and_manual_selection(self):
        self.assertEqual(self.e.select(h.GPU, False), h.ADAPTIVE)
        self.assertEqual(self.e.select(h.AUTO, True), h.GPU)
        self.e.draw(1)
        self.p.CreateBindEntityNew.assert_not_called()
        self.assertEqual(self.e.select(h.LOCATOR), h.LOCATOR)
        self.q.Set.assert_any_call('query.mod.gpu', 0.)
        self.e.clear()
        self.q.Set.assert_called_with('query.mod.loc', 0.)
        self.assertNotIn(h.LOCATOR, self.fx.choices(h.AUTO, True))
        self.assertRaises(ValueError, h.Effect, 'a', (0,0,0), order=(h.LOCATOR,))
        self.assertRaises(ValueError, self.e.select, 'missing')

    def test_failed_query_native_and_projection(self):
        self.q.Set.return_value = False
        self.assertEqual(self.e.select(h.AUTO, True), h.ADAPTIVE)
        self.p.CreateBindEntityNew.return_value = 0
        self.p.Create.return_value = 99
        self.assertEqual(self.e.draw(1), h.PROJECTED)
        self.assertEqual(self.p.Create.call_args.args[0], 'mod:world')
        self.p.SetRot.assert_called_with(99, (-20, -200, 0.))
        self.e.select(h.OFF)
        self.e.clear()
        self.p.Remove.assert_called_once_with(99)

    def test_manual_dynamic_and_independent_anchors(self):
        other = h.HandEmitter(self.fx, self.p, self.f, 'b', self.c)
        self.p.CreateBindEntityNew.side_effect = [10, 11, 12]
        self.e.select(h.MANUAL)
        other.select(h.DYNAMIC)
        self.e.draw(1)
        other.draw(1)
        self.assertEqual([c.args[0] for c in self.p.CreateBindEntityNew.call_args_list],
                         ['mod:puff', 'mod:spark'])
        self.p.EmitManually.assert_called_once_with(10)
        self.e.clear()
        self.p.Remove.assert_called_once_with(10)
        self.p.Exist.return_value = False
        other.tick()
        other.draw(2)
        self.assertEqual(other.emitter, 12)

    def test_far_loss_and_failed_scale_do_not_hide_near(self):
        self.e.select()
        self.q.EvalMolangExpression.return_value = {'value': 0}
        self.f.CreateActorMotion.return_value.GetMotion.return_value = (0, 0, 1)
        self.p.CreateBindEntityNew.side_effect = [9, 10, 11]
        self.p.SetVariable.side_effect = [False, True]
        self.e.draw(1)
        self.p.Remove.assert_called_once_with(10)
        self.assertFalse(self.e.distant)
        self.e.draw(2)
        self.assertTrue(self.e.distant)
        self.p.Exist.side_effect = [True, False]
        self.e.tick()
        self.p.Show.assert_called_with(9)
        self.assertIsNone(self.e.far)
        self.e.clear()
        self.p.Remove.assert_called_with(9)
