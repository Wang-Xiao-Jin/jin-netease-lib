# -*- coding: utf-8 -*-
"""NetEase hand rendering helpers. Asset builders return JSON-compatible values."""


def rename_bone(model, source, target):
    """Rename a bone in place without orphaning its children."""
    bones = model['bones']
    if source != target and any(b['name'] == target for b in bones):
        raise ValueError('Duplicate bone: ' + target)
    bone = next(b for b in bones if b['name'] == source)
    bone['name'] = target
    for child in bones:
        if child.get('parent') == source:
            child['parent'] = target
    return bone


def bind_model(model, identifier, slot='held_slot'):
    """Bind all roots to a single item slot, preserving nested bones and locators."""
    bones = model['bones']
    if any(b['name'] == slot for b in bones):
        raise ValueError('Slot already exists: ' + slot)
    model['description']['identifier'] = identifier
    for bone in bones:
        bone.setdefault('parent', slot)
    bones.insert(0, {'name': slot, 'binding': 'q.item_slot_to_bone_name(c.item_slot)', 'pivot': [0, 0, 0]})
    return model


def sprite_model(identifier, locators=None, size=16):
    """Two-sided 2D sprite, with optional locators even when the sprite is hidden."""
    if size <= 0:
        raise ValueError('Sprite size must be positive')
    half = size // 2 if size % 2 == 0 else size / 2.0
    plane = {'origin': [-half, -half, 0], 'size': [size, size, 0], 'uv': {
        'north': {'uv': [0, 0], 'uv_size': [size, size]},
        'south': {'uv': [size, 0], 'uv_size': [-size, size]}}}
    sprite = {'name': 'sprite', 'pivot': [0, 0, 0], 'cubes': [plane]}
    if locators:
        sprite['locators'] = dict(locators)
    return bind_model({'description': {'texture_width': size, 'texture_height': size},
                       'bones': [sprite]}, identifier)


def icon_offsets(mode, shift=None):
    """Value of netease:render_offsets. None means the unmodified native icon."""
    if mode == 'icon':
        return None
    if mode == 'model':
        return {'controller_scale': 0.0}
    if mode == 'model_icon' and shift is not None and len(shift) == 3:
        return {'controller_position_adjust': list(shift)}
    raise ValueError('Expected icon, model, or model_icon with a three-axis shift')


def icon_pose(position, bone='rightitem'):
    return {'loop': True, 'bones': {bone: {'position': list(position)}}}


def view_transform(first, third):
    """Combine the same channels of two held-slot transforms."""
    result = {}
    for key, values in third.items():
        if len(first[key]) != len(values):
            raise ValueError('Different vector sizes for ' + key)
        result[key] = ['c.is_first_person ? %s : (%s)' % pair for pair in zip(first[key], values)]
    return result


def controller(geometry='Geometry.default', visibility=None):
    data = {'geometry': geometry, 'materials': [{'*': 'Material.default'}], 'textures': ['Texture.default']}
    if visibility is not None:
        data['part_visibility'] = visibility
    return data


def arm_controller(arm='rightArm', sleeve='rightSleeve'):
    return controller(visibility=[{'*': False}, {arm: True}, {sleeve: True}])


def attachable(identifier, geometry, texture, renderer, animation, item=None,
               first_only=False, item_condition='', hand_geometry=None, hand_animation=None):
    """Return an attachable description. Use a distinct identifier for an item binding."""
    if bool(hand_geometry) != bool(hand_animation) or (first_only and hand_geometry):
        raise ValueError('Two-view geometry requires both hand geometry and hand animation')
    if first_only:
        renderer = {renderer: 'c.is_first_person && !q.is_in_ui'}
    data = {'identifier': identifier, 'materials': {'default': 'entity_alphatest'},
            'geometry': {'default': geometry}, 'textures': {'default': texture},
            'render_controllers': [renderer], 'animations': {'hold': animation},
            'scripts': {'animate': ['hold']}}
    if hand_geometry:
        data['geometry']['hand'] = hand_geometry
        data['animations']['hand'] = hand_animation
        data['scripts']['animate'] = [{'hold': '!c.is_first_person'}, {'hand': 'c.is_first_person'}]
    if item:
        data['item'] = {item: "query.owner_identifier == 'minecraft:player'" + item_condition}
    return data


def mainhand_condition(items, first_person=True, bound=None):
    """Use the player's view variable, not the attachable render context."""
    if not items or not isinstance(items, (tuple, list)):
        raise ValueError('Provide a nonempty sequence of item identifiers')
    if first_person:
        guard = 'v.is_first_person && !q.is_in_ui && !q.is_spectator'
    else:
        if not bound:
            raise ValueError('A player-bound guard is required for third-person icon queries')
        guard = '!v.is_first_person && ' + bound
    return "%s && q.is_item_name_any('slot.weapon.mainhand', %s)" % (
        guard, ', '.join("'%s'" % name for name in items))


class PlayerBindings(object):
    """Track partial registration per actor. The host owns events and retry timing."""

    def __init__(self):
        self.animations = set()
        self.scripts = set()
        self.attempts = 0
        self.arm_ready = False

    def register(self, render, poses, arm=None, allow_missing_arm=False):
        """poses contains (alias, animation, condition); arm is (controller, condition)."""
        self.attempts += 1
        complete = True
        for alias, animation, condition in poses:
            if alias not in self.animations and render.AddPlayerAnimation(alias, animation):
                self.animations.add(alias)
            if alias in self.animations and alias not in self.scripts:
                if render.AddPlayerScriptAnimate(alias, condition, True):
                    self.scripts.add(alias)
            if alias not in self.scripts:
                complete = False
        if arm and not self.arm_ready:
            self.arm_ready = bool(render.AddPlayerRenderController(*arm))
        if not complete or (arm and not self.arm_ready and not allow_missing_arm):
            return False
        return render.RebuildPlayerRender()
