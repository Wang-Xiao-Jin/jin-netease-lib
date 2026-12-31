# -*- coding: utf-8 -*-
"""Call from a server system after the entity and its components are ready."""
from netease_physics.model import Policy, Shape
from netease_physics.runtime import Physics


def create_world(server_api, gravity):
    # gravity must match the magnitude used by the scene, in blocks/s^2.
    policy = Policy({
        'crate': Shape((0.6, 0.8, 0.6), material=(0.8, 0.6, 0.1)),
        # Two feet joined by a top bar. Each pair is (local center, half extents).
        'arch': Shape((1.0, 1.0, 0.5), parts=(
            ((-0.4, 0.4, 0), (0.1, 0.4, 0.25)),
            ((0.4, 0.4, 0), (0.1, 0.4, 0.25)),
            ((0, 0.9, 0), (0.5, 0.1, 0.25)),
        )),
    }, gravity=gravity)
    return Physics(server_api.GetEngineCompFactory(), server_api.GetLevelId(),
                   server_api.GetMinecraftEnum(), policy)


def attach_new_crate(engine, actor_id, dimension):
    # Only use on a new entity owned by the caller, with no existing PxActor.
    if not engine.factory.CreateControlAi(actor_id).SetBlockControlAi(False, False):
        raise RuntimeError('Unable to configure the entity')
    return engine.add(actor_id, 'crate', dimension)


def kick(engine, actor_id):
    body = engine.props[actor_id]
    return body.impulse(engine, (1.5, 2.0, 0.0))
