# -*- coding: utf-8 -*-
"""Settings are scoped to a policy. Each step sees one immutable snapshot."""
from math import isinf, isnan

IGNORE, SENSOR, A_ONLY, B_ONLY, BOTH = range(5)
BEGIN, STAY, END = 1, 2, 4
ATTACK, USE, PICK, PLACE = 1, 2, 4, 8
REVERSE = (IGNORE, SENSOR, B_ONLY, A_ONLY, BOTH)

DEFAULTS = dict(query_mask=15, action_feedback=True, placement_adjust=True,
                gravity_enabled=True, sleep=True, diagnostics=False,
                external_torque=True, contact_torque=True, manifold=True, support_polygon=True, joint_support=True, fast_sweep=True,
                rolling_contact=False,
                swept_bounds=True, contact_cache=True, angular_ccd=True, relative_ccd=True,
                air_drag=0., water_drag=0., buoyancy=0., break_impulse=0., debug_draw=False,
                dynamic_friction=None, static_friction=None, restitution=None,
                lock_rotation=(False,) * 3, lock_translation=(False,) * 3)


def validate(values):
    for key, value in values.items():
        if key not in DEFAULTS:
            raise KeyError(key)
        default = DEFAULTS[key]
        if key == 'query_mask':
            valid = type(value) is int and 0 <= value <= 15
        elif isinstance(default, bool):
            valid = type(value) is bool
        elif isinstance(default, tuple):
            valid = isinstance(value, tuple) and len(value) == 3 and all(type(v) is bool for v in value)
        else:
            valid = (type(value) in (int, float) and not isnan(value) and not isinf(value)
                     and value >= 0 and (key != 'restitution' or value <= 1))
        if not valid:
            raise ValueError("Invalid physics option: " + key)


class Scope(object):
    def __init__(self, settings, scope, key=None):
        self.settings, self.scope, self.key = settings, scope, key

    def configure(self, **values):
        validate(values)
        if 'diagnostics' in values and self.scope != 'world':
            raise ValueError("diagnostics is world-wide")
        self.settings.queue.append((self.scope, self.key, values))
        return self

    def reset(self, *keys):
        if not keys or any(k not in DEFAULTS for k in keys):
            raise KeyError(keys)
        self.settings.queue.append((self.scope, self.key, dict.fromkeys(keys)))
        return self


class Settings(object):
    def __init__(self):
        self.queue = []
        self.values = {}
        self.layers = {}
        self.epoch = 0
        self.stats = {}
        self.step = 0
        self.rules = {}
        self.relations = []
        self.contacts = {}
        self.projections = {}
        self.listener = None

    def flush(self):
        if not self.queue and not self.relations:
            return
        for a, b, mode, mask in self.relations:
            self.rules[a, b] = mode, mask
            self.rules[b, a] = REVERSE[mode], mask
        self.relations = []
        for scope, key, values in self.queue:
            current = self.values.setdefault((scope, key), {})
            for k, v in values.items():
                if v is None:
                    current.pop(k, None)
                else:
                    current[k] = v
        self.queue = []
        self.epoch += 1
        if not self.enabled():
            self.stats.clear()

    def enabled(self):
        return self.values.get(('world', None), {}).get('diagnostics', False)

    def scopes(self, body):
        return (('world', None), ('layer', self.layers.get(body.kind, body.kind)),
                ('kind', body.kind), ('body', body))

    def resolve(self, body):
        if body.options_epoch != self.epoch:
            result = DEFAULTS.copy()
            for path in self.scopes(body):
                result.update(self.values.get(path, {}))
            body.options_epoch, body.options = self.epoch, result
        return body.options

    def forget(self, body):
        self.values.pop(('body', body), None)
        self.queue = [item for item in self.queue if item[1] is not body]


    def pair(self, a, b, response, events=0):
        if not a or not b or type(response) is not int or response not in REVERSE:
            raise ValueError("Invalid contact rule")
        if a == b and response in (A_ONLY, B_ONLY):
            raise ValueError("One-way rules need distinct layers")
        if type(events) is not int or not 0 <= events <= 7:
            raise ValueError("Invalid contact mask")
        # The external scene has no writable rigid body in this solver.
        if ((a in ('block', 'mob', 'player') and response in (A_ONLY, BOTH))
                or (b in ('block', 'mob', 'player') and response in (B_ONLY, BOTH))):
            raise ValueError("Cannot apply physics impulses to external actors")
        if 'block' in (a, b) and (events or response == SENSOR):
            raise ValueError("Terrain does not produce entity events")
        self.relations.append((a, b, response, events))

    def layer(self, body):
        return self.layers.get(body.kind, body.kind)

    def rule(self, body, target, default):
        return self.rules.get((self.layer(body), target), (default, 0))

    def deliver(self, dimension, hits):
        if not self.listener:
            self.contacts.clear()
            return
        previous = self.contacts.get(dimension, {})
        self.contacts[dimension] = hits
        for key, item in list(hits.items()):
            event = STAY if key in previous else BEGIN
            if item[2] & event:
                self.listener(event, item[0], item[1])
        for key, item in list(previous.items()):
            if key not in hits and item[2] & END:
                self.listener(END, item[0], item[1])
