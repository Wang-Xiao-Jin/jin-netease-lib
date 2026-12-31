# -*- coding: utf-8 -*-
"""Settings are scoped to a policy. Each step sees one immutable snapshot."""
from math import isinf, isnan

DEFAULTS = dict(gravity_enabled=True, sleep=True, diagnostics=False,
                external_torque=True,
                dynamic_friction=None, static_friction=None, restitution=None,
                lock_rotation=(False,) * 3, lock_translation=(False,) * 3)


def validate(values):
    for key, value in values.items():
        if key not in DEFAULTS:
            raise KeyError(key)
        default = DEFAULTS[key]
        if isinstance(default, bool):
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

    def flush(self):
        if not self.queue:
            return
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
