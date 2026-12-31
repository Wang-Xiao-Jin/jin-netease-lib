# -*- coding: utf-8 -*-
"""Public physics API. No automatic event subscriptions."""
from jin_netease_lib.model import Shape, Policy
from jin_netease_lib.runtime import Physics
from jin_netease_lib.settings import (
    DEFAULTS, Scope, IGNORE, SENSOR, A_ONLY, B_ONLY, BOTH,
    BEGIN, STAY, END, ATTACK, USE, PICK, PLACE)
from jin_netease_lib.picking import ray_parts
from jin_netease_lib.placement import fit_face, blocking_block
from jin_netease_lib.sweep import cast

NEW, ADOPT = 'new', 'adopt'
Box = Shape


class World(Physics):
    @classmethod
    def from_server(cls, api, gravity, viewpoints=tuple):
        return cls(api.GetEngineCompFactory(), api.GetLevelId(), api.GetMinecraftEnum(),
                   Policy({}, gravity), viewpoints)

    def define(self, kind, shape, layer=None, density=10.):
        if not kind or kind in self.policy.shapes or not isinstance(shape, Shape):
            raise ValueError('Expected a new named shape')
        if not 0 < density < float('inf'):
            raise ValueError('Invalid density')
        self.policy.shapes[kind] = shape
        self.policy.settings.layers[kind] = layer or kind
        self.densities[kind] = density
        return self.kind(kind)

    def attach(self, entity_id, dimension, kind, ownership=NEW):
        if ownership not in (NEW, ADOPT):
            raise ValueError('Unknown ownership mode')
        return self.add(entity_id, kind, dimension, ownership == NEW, self.densities.get(kind, 10.))

    def configure(self, **values):
        return Scope(self.policy.settings, 'world').configure(**values)

    def reset(self, *keys):
        return Scope(self.policy.settings, 'world').reset(*keys)

    def layer(self, name):
        return Scope(self.policy.settings, 'layer', name)

    def kind(self, name):
        if name not in self.policy.shapes:
            raise KeyError(name)
        return Scope(self.policy.settings, 'kind', name)

    def pair(self, a, b, response, events=0):
        self.policy.settings.pair(a, b, response, events)

    def on_contact(self, listener):
        if listener is not None and not callable(listener):
            raise TypeError("Expected a callback or None")
        self.policy.settings.listener = listener

    def raycast(self, ray, dimension, mask=ATTACK | USE | PICK | PLACE):
        def candidates():
            for body in self.props.values():
                if body.dimension != dimension or not (self.policy.settings.resolve(body)['query_mask'] & mask):
                    continue
                foot = self.pos(body.actor)
                rotation = self.policy.rotation(body)
                if foot and rotation:
                    yield body.actor, foot, rotation, self.policy.shapes[body.kind].parts
        return ray_parts(ray, candidates())

    def fit_face(self, body, block, point, normal, pose, make_pose, accept):
        config = self.policy.settings.resolve(body)
        if not config['placement_adjust']:
            if blocking_block(pose, self, body.dimension, {}) or not accept(pose):
                return None
            return pose
        return fit_face(self, body.dimension, block, point, normal, pose, make_pose, accept)

    def capabilities(self):
        return DEFAULTS.copy()

    def get_statistics(self):
        return dict(self.policy.settings.stats)

    before_step = Physics.before
    after_step = Physics.after
    remove = Physics.removed
