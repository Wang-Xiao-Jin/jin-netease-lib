import unittest
from unittest.mock import Mock

from jin_netease_lib import held_effect as h


class RoutingTest(unittest.TestCase):
    def setUp(self):
        self.fx = h.Effect('mod:fire', (1, -2, 3), gpu='query.mod.gpu', locator='query.mod.loc',
                           flight=h.Flight('variable.scale', -.2, 1.), dynamic='mod:spark',
                           projection=((1., 0., 1.), 5., -.2, 70.), manual='mod:puff',
                           projected_effect='mod:world', policies={
                               'mod:fire': dict(position=True, rotation=True),
                               'mod:world': dict(position=True, rotation=True),
                               'mod:spark': dict(position=True, rotation=True),
                               'mod:puff': dict(position=True, rotation=True, manual=True, native=True)})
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

    def spec(self, local=None, extras=None):
        parts = {'minecraft:emitter_rate_steady': {}, 'minecraft:emitter_lifetime_looping': {}}
        if local is not None:
            parts['minecraft:emitter_local_space'] = local
        parts.update(extras or {})
        return h.Effect.from_particle({'particle_effect': {
            'description': {'identifier': 'demo:anchor'}, 'components': parts}},
            (1,2,3), gpu='q.gpu', flight=self.fx.flight, dynamic='mod:spark',
            locator='q.loc', projection=self.fx.projection)

    def test_world_and_mixed_spaces_keep_native_motion_for_all_preferences(self):
        for flags in (None, {}, dict(position=False), dict(velocity=True),
                      dict(position=True), dict(position=True, rotation=True, velocity=True),
                      dict(position=True, rotation=True, scale=True)):
            spec = self.spec(flags)
            for mode in h.MODES:
                self.assertEqual(spec.choices(mode, True), () if mode == h.OFF else (h.BOUND,))
            engine = h.HandEmitter(spec, self.p, self.f, 'player', self.c)
            engine.select(h.GPU, True)
            engine.draw(1)
            self.p.CreateBindEntityNew.assert_called_with('demo:anchor','player','rightitem',(1,2,3),(0,0,0))
            self.p.SetRelative.assert_not_called()
            self.q.Set.assert_not_called()
            engine.clear()

    def test_only_local_loops_use_gpu_or_depth_compensation(self):
        local = dict(position=True, rotation=True)
        self.assertEqual(self.spec(local).choices(h.AUTO, True), (h.GPU,h.ADAPTIVE,h.BOUND))
        self.assertEqual(self.spec(local).choices(h.AUTO, False), (h.ADAPTIVE,h.BOUND))
        self.assertEqual(self.spec(local, {'minecraft:particle_motion_collision': {}}).choices(
            h.AUTO, True), (h.BOUND,))
        self.assertEqual(h.Effect('unknown', (0,0,0), gpu='q.gpu').choices(h.AUTO, True), (h.BOUND,))
        self.assertRaises(ValueError, self.spec, dict(rotation=True))
        self.assertRaises(ValueError, self.spec, dict(position='false'))

    def test_manual_uses_original_id_and_once_does_not_rearm_each_tick(self):
        for manual in (True, False):
            parts = {'minecraft:emitter_lifetime_once': {}}
            if manual:
                parts['minecraft:emitter_rate_manual'] = {}
            spec = self.spec(None, parts)
            engine = h.HandEmitter(spec, self.p, self.f, 'player', self.c)
            self.p.reset_mock()
            self.assertEqual(engine.select(), h.MANUAL if manual else h.BOUND)
            engine.draw(1)
            self.assertEqual(self.p.CreateBindEntityNew.call_args.args[0], 'demo:anchor')
            self.assertEqual(self.p.EmitManually.called, manual)
            self.p.Exist.return_value = False
            engine.tick()
            engine.draw(2)
            self.assertEqual(self.p.CreateBindEntityNew.call_count, 1)
            engine.select()
            engine.draw(3)
            self.assertEqual(self.p.CreateBindEntityNew.call_count, 2)
            engine.clear()

    def test_arbitrary_molang_stays_on_native_without_an_explicit_mapping(self):
        spec = self.spec(dict(position=True, rotation=True), {
            'minecraft:particle_initial_speed': 'query.is_sprinting ? math.sin(v.particle_age * 6) : 1'})
        self.assertEqual(spec.choices(h.GPU, True), (h.BOUND,))

    def test_mapping_only_exempts_expressions_from_native_routing(self):
        name = 'demo:anchor'
        parts = {
            'minecraft:emitter_local_space': {'position': True, 'rotation': True},
            'minecraft:emitter_rate_steady': {},
            'minecraft:emitter_lifetime_looping': {},
            'minecraft:particle_initial_speed': 'math.random(1, 2)',
        }
        for field, value in (
                ('expression_only', None),
                ('minecraft:particle_motion_collision', {}),
                ('minecraft:particle_lifetime_events', {'expiration_event': 'end'}),
                ('events', {'end': {'particle_effect': {'effect': 'demo:puff', 'type': 'emitter'}}}),
                ('curves', {'variable.size': {'type': 'linear', 'nodes': [0, 1],
                                            'input': 'variable.particle_age'}})):
            with self.subTest(field=field):
                effect = {'description': {'identifier': name}, 'components': parts.copy()}
                if value is not None:
                    target = effect['components'] if field.startswith('minecraft:') else effect
                    target[field] = value
                index = h.particle_index([{'particle_effect': effect}], mapped={name})
                spec = h.Effect(name, (0, 0, 0), policies=index, gpu='q.gpu', flight=self.fx.flight)
                expected = (h.GPU, h.ADAPTIVE, h.BOUND) if value is None else (h.BOUND,)
                self.assertEqual(spec.choices(h.GPU, True), expected)

    def test_plume_lags_motion_limits_angle_and_recovers_after_teleport(self):
        import math
        plume = h.Plume()
        self.assertEqual(plume.direction((0,0,0), 0), (0,1,0))
        for i in range(1, 11):
            x, y, z = plume.direction((i,0,0), .05*i)
        self.assertAlmostEqual(x / y, -math.tan(.55))
        self.assertEqual(z, 0)
        for i in range(11, 31):
            x, y, z = plume.direction((10,0,0), .05*i)
        self.assertLess(abs(x), .00001)
        plume.direction((11,1,0), 1.55)
        self.assertEqual(plume.direction((14,1,0), 1.6), (0,1,0))

    def test_plume_lives_only_for_the_current_hand(self):
        self.fx.plume = ('x','y','z','time')
        self.e.select(h.GPU, True)
        self.e.draw(10.)
        self.q.Set.assert_called_with('time', 0.)
        self.c.GetPosition.return_value = (1.5, 2, 3)
        self.e.draw(10.05)
        self.assertLess(self.e.plume.wind[0], 0.)
        self.e.clear()
        self.assertIsNone(self.e.plume)
        self.p.CreateBindEntityNew.assert_not_called()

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
        self.assertEqual(self.e.draw(0), h.ADAPTIVE)
        self.p.Create.assert_not_called()
        self.e.select(h.PROJECTED)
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
