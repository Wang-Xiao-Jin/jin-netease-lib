# -*- coding: utf-8 -*-
"""Public physics API. No automatic event subscriptions."""
from jin_netease_lib.model import Shape, Policy
from jin_netease_lib.runtime import Physics
from jin_netease_lib.settings import (
    DEFAULTS, Scope, IGNORE, SENSOR, A_ONLY, B_ONLY, BOTH,
    BEGIN, STAY, END, ATTACK, USE, PICK, PLACE)
from jin_netease_lib.picking import ray_parts
from jin_netease_lib.placement import fit_face, blocking_block, on_face
from jin_netease_lib.sweep import cast

NEW, ADOPT = 'new', 'adopt'
Box = Shape



FIXED, ROPE = 'fixed', 'rope'


def create_joint(joints, parent, actor, anchor, point, mode=FIXED, slack=0.):
    """A zero id is valid. Only destroy the newly created joint on failure."""
    if mode == FIXED:
        return joints.CreateFixedJoint(parent or '', actor, tuple(anchor), tuple(point))
    if mode != ROPE or not 0. <= slack < float('inf'):
        raise ValueError('Invalid joint mode or slack')
    key = joints.CreateDistanceJoint(parent or '', actor, tuple(anchor), tuple(point))
    if key is not None and not joints.SetDistanceJointParams(key, 0., slack, 0., 0., 2):
        joints.DestroyJoint(key)
        return None
    return key


class Joint(object):
    def __init__(self, world, body, parent, hit, block, normal, mode, slack):
        self.world, self.body, self.parent = world, body, parent
        self.hit, self.block, self.normal = tuple(hit), block, normal
        self.mode, self.slack, self.key = mode, slack, None
        self.backend = world.factory.CreatePhysx(world.level)

    def supported(self):
        if self.parent is not None:
            return self.world.props.get(self.parent.actor) is self.parent
        bounds = self.world.blocks.GetBlockCollision(self.block, self.body.dimension)
        return None if not bounds else on_face(self.hit, self.normal, bounds)

    def configure(self, enabled):
        if type(enabled) is not bool or self not in self.world.joints:
            raise ValueError('Invalid joint or switch')
        if enabled == (self.key is not None):
            return self
        body, parent = self.body, self.parent
        if enabled:
            if not self.supported() or self.world.props.get(body.actor) is not body:
                raise ValueError('Invalid support or body')
            if not body.activate(self.world) or (parent and not parent.activate(self.world)):
                raise RuntimeError('Cannot wake attached body')
            actor = parent.actor if parent else None
            key = create_joint(self.backend, actor, body.actor, self.hit, self.hit, self.mode, self.slack)
            if key is None:
                raise RuntimeError('Joint creation failed')
            self.key = key
            if parent:
                self.world.policy.exclusions.add(frozenset((actor, body.actor)))
            elif self.mode == FIXED:
                body.anchored = True
        else:
            if self.backend.DestroyJoint(self.key) is False and self.backend.GetJointFrames(self.key):
                raise RuntimeError('Joint is still connected')
            self.key = None
            if parent:
                pair = frozenset((parent.actor, body.actor))
                if not any(j.key is not None and j.parent and
                           frozenset((j.body.actor, j.parent.actor)) == pair for j in self.world.joints):
                    self.world.policy.exclusions.discard(pair)
            else:
                body.anchored = any(j.body is body and not j.parent and j.mode == FIXED
                                    and j.key is not None for j in self.world.joints)
            if self.world.props.get(body.actor) is body and not body.anchored:
                body.phys.WakeUp()
        return self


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

    def _attach(self, body, parent, hit, block, normal, mode, slack):
        if body is parent or (parent and parent.dimension != body.dimension):
            raise ValueError('Invalid joint endpoints')
        joint = Joint(self, body, parent, hit, block, normal, mode, slack)
        self.joints.add(joint)
        try:
            return joint.configure(True)
        except Exception:
            self.joints.discard(joint)
            raise

    def attach_to_block(self, body, block, hit, normal, mode=FIXED, slack=0.):
        return self._attach(body, None, hit, tuple(block), tuple(normal), mode, slack)

    def connect(self, body, parent, hit, mode=FIXED, slack=0.):
        return self._attach(body, parent, hit, None, None, mode, slack)

    def detach_joint(self, joint):
        if joint in self.joints:
            joint.configure(False)
            self.joints.remove(joint)

    def removed(self, actor):
        for joint in tuple(self.joints):
            if joint.body.actor == actor or (joint.parent and joint.parent.actor == actor):
                self.detach_joint(joint)
        return Physics.removed(self, actor)

    def before(self, args):
        if args['deltaTime'] > 0:
            for joint in tuple(self.joints):
                if joint.key is not None and joint.body.dimension == args['dimensionId']:
                    if joint.supported() is False or not joint.backend.GetJointFrames(joint.key):
                        self.detach_joint(joint)
        Physics.before(self, args)

    before_step = before
    after_step = Physics.after
    remove = removed
