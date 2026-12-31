# -*- coding: utf-8 -*-
import unittest

from jin_netease_lib import held_item as hand, held_pose as pose


class Renderer(object):
    def __init__(self):
        self.calls = []

    def AddPlayerAnimation(self, alias, name):
        self.calls.append('pose')
        return True

    def AddPlayerScriptAnimate(self, alias, condition, blend):
        self.calls.append('script')
        return self.calls.count('script') > 1

    def AddPlayerRenderController(self, name, condition):
        self.calls.append('arm')
        return True

    def RebuildPlayerRender(self):
        self.calls.append('rebuild')
        return True


class HeldItemTest(unittest.TestCase):
    def test_sprite_and_native_icon(self):
        model = hand.sprite_model('geometry.demo', {'tip': [0, 8, 0]})
        slot, sprite = model['bones']
        self.assertEqual(sprite['parent'], slot['name'])
        self.assertEqual(sprite['locators']['tip'], [0, 8, 0])
        self.assertEqual(sprite['cubes'][0]['uv']['south']['uv_size'], [-16, 16])
        self.assertIsNone(hand.icon_offsets('icon'))
        self.assertEqual(hand.icon_offsets('model'), {'controller_scale': 0.0})
        self.assertRaises(ValueError, hand.bind_model, model, 'geometry.duplicate')

    def test_model_and_third_person_icon(self):
        model = {'description': {}, 'bones': [{'name': 'root'}, {'name': 'tip', 'parent': 'root'}]}
        hand.rename_bone(model, 'root', 'handle')
        hand.bind_model(model, 'geometry.tool')
        self.assertEqual(model['bones'][2]['parent'], 'handle')
        self.assertEqual(model['bones'][1]['parent'], 'held_slot')
        self.assertRaises(ValueError, hand.rename_bone, model, 'tip', 'handle')
        desc = hand.attachable('demo:tool_hand', 'geometry.tool', 'textures/tool', 'solid',
                               'animation.tool', 'demo:tool', first_only=True)
        self.assertNotIn('particle_effects', desc)
        self.assertEqual(desc['render_controllers'], [{'solid': 'c.is_first_person && !q.is_in_ui'}])
        self.assertEqual(hand.icon_offsets('model_icon', (3, 0, 0)), {'controller_position_adjust': [3, 0, 0]})
        self.assertRaises(ValueError, hand.mainhand_condition, ['demo:tool'], False)
        self.assertIn('q.mod.ready', hand.mainhand_condition(['demo:tool'], False, 'q.mod.ready'))

    def test_two_views_use_one_binding(self):
        desc = hand.attachable('demo:a_hand', 'geometry.a', 'textures/a', 'renderer', 'animation.a',
                               'demo:a', hand_geometry='geometry.b', hand_animation='animation.b')
        self.assertEqual(desc['geometry']['hand'], 'geometry.b')
        self.assertEqual(desc['scripts']['animate'], [{'hold': '!c.is_first_person'}, {'hand': 'c.is_first_person'}])
        self.assertEqual(hand.view_transform({'scale': [2]}, {'scale': [1]})['scale'],
                         ['c.is_first_person ? 2 : (1)'])

    def test_registration_retries_only_missing_parts(self):
        renderer = Renderer()
        bindings = hand.PlayerBindings()
        poses = [('tool', 'animation.tool', '1')]
        arm = ('controller.render.demo', '1')
        self.assertFalse(bindings.register(renderer, poses, arm))
        self.assertTrue(bindings.register(renderer, poses, arm))
        self.assertEqual(renderer.calls, ['pose', 'script', 'arm', 'script', 'rebuild'])

    def test_grip_and_locator(self):
        grip = pose.Grip((0, 0, 0), 0, 0, 0.5, (1, 1, 1), (0, 0, 0))
        self.assertEqual(pose.held(grip)['scale'], [2, 2, 2])
        self.assertEqual(pose.locator_offset(grip, (0, 1, 0), (0, 0, 0)), (0, 3.5, 0))
        self.assertEqual(len(pose.arm(grip, (0, 0, 0), (0, 0, 0))[0]), 3)
