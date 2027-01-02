"""Build a skinned, screen-facing particle pass. Python 3 only, no game imports."""
from copy import deepcopy
from dataclasses import dataclass
from math import ceil, isfinite
import re


def _num(value):
    if not isinstance(value, (float, int)) or not isfinite(value):
        raise ValueError('Expected finite number')
    return str(float(value))


def _vec(values, n):
    if len(values) != n:
        raise ValueError('Expected %s numbers' % n)
    return 'vec%d(%s)' % (n, ', '.join(map(_num, values)))


@dataclass(frozen=True)
class Profile:
    """One batch every 1/rate seconds. Coordinates are right/up, in hand projection units."""
    rate: float
    lifetime: float
    size: float
    velocity: tuple = (0., 0.)
    offset: tuple = (0., 0.)
    acceleration: tuple = (0., 0.)
    spread: tuple = (0., 0.)
    drag: float = 0.
    radial: tuple = (0., 0.)
    direction: tuple = None
    spin: float = 0.
    end_size: float = 0.
    scale: float = 1.
    start: tuple = (1., 1., 1., 1.)
    end: tuple = (1., 1., 1., 0.)
    power: tuple = (1., 1., 1., 1.)
    batch: int = 1
    additive: bool = False
    plume: bool = False
    min_lifetime: float = None

    def __post_init__(self):
        if not isinstance(self.batch, int) or self.batch < 1:
            raise ValueError('Invalid batch')
        for v in (self.rate, self.lifetime, self.size, self.scale, self.min_age):
            if float(_num(v)) <= 0:
                raise ValueError('Positive rate, lifetime, size and scale required')
        if self.min_age > self.lifetime or self.drag < 0 or self.end_size < 0 or self.count > 128:
            raise ValueError('Invalid profile or more than 128 simultaneous particles')
        for vector in (self.velocity, self.offset, self.acceleration, self.spread):
            _vec(vector, 2)
        for vector in (self.start, self.end, self.power):
            _vec(vector, 4)
        _vec(self.radial, 2)
        if self.direction is not None:
            if len(self.direction) != 2:
                raise ValueError('Expected minimum and maximum direction')
            for xyz in self.direction:
                _vec(xyz, 3)
        _num(self.spin)
        if not 0 <= self.radial[0] <= self.radial[1]:
            raise ValueError('Invalid radial speed range')
        if min(self.power) <= 0 or min(self.spread) < 0:
            raise ValueError('Invalid color power or spread')

    @property
    def min_age(self):
        return self.lifetime if self.min_lifetime is None else self.min_lifetime

    @property
    def count(self):
        return ceil(self.rate * self.lifetime) * self.batch

    def seeds(self, tip):
        # One UV strip per live slot. Draw old sparks before new ones for alpha blending.
        x, y, z = tip
        return [{'origin': [round(x - .05, 5), round(y - .1, 5), round(z - .05, 5)], 'size': [.1] * 3,
                 'uv': {'up': {'uv': [i * 4, 0], 'uv_size': [2, 32]}}}
                for i in reversed(range(self.count))]

    def geometry(self, model, identifier, anchor, tip=None):
        """Clone only the anchor's transform chain. Never mutate the item or copy body cubes."""
        by_name = {bone['name']: bone for bone in model['bones']}
        if len(by_name) != len(model['bones']):
            raise ValueError('Duplicate bone')
        chain = []
        name = anchor
        while name:
            if name in chain or name not in by_name:
                raise ValueError('Missing or cyclic bone: ' + name)
            chain.append(name)
            name = by_name[name].get('parent')
        bones = [{k: deepcopy(v) for k, v in by_name[name].items()
                  if k in ('name', 'parent', 'pivot', 'rotation', 'binding', 'mirror')}
                 for name in reversed(chain)]
        bones[-1]['cubes'] = self.seeds(bones[-1]['pivot'] if tip is None else tip)
        description = dict(model['description'], identifier=identifier, texture_width=self.count * 4,
                           texture_height=32)
        return {'description': description, 'bones': bones}

    def plume_scale(self, queries):
        """Carry the rise direction and ignition count through a tip-centered seed transform."""
        if not self.plume or len(queries) != 4:
            raise ValueError('Plume profiles require four query names')
        x, y, z, elapsed = queries
        count = ceil(self.rate * self.lifetime)
        live = f'math.min({count}, 1 + math.floor({elapsed} * {_num(self.rate)}))'
        return [f'(4.0 * {live} + 2.0 + {x}) / 16.0', f'2.0 + math.atan2({z}, {y}) / 180.0', 1.0]

    def shaders(self):
        """Solve dv/dt = acceleration - drag * v analytically for each birth."""
        n = _num
        travel = 'vec2 travel = velocity * age + 0.5 * acc * age * age;'
        if self.drag:
            travel = f"""float integral = (1.0 - exp(-{n(self.drag)} * age)) / {n(self.drag)};
    vec2 travel = velocity * integral + acc * ((age - integral) / {n(self.drag)});"""
        burst = ''
        if self.radial[1]:
            burst = f"""float direction = 6.2831853 * noiseAt(key + 7.0);
    velocity += vec2(cos(direction), sin(direction)) * mix({n(self.radial[0])}, {n(self.radial[1])}, noiseAt(key + 9.0));"""
        if self.direction:
            burst = f"""vec3 ray = mix({_vec(self.direction[0],3)}, {_vec(self.direction[1],3)},
                   vec3(noiseAt(key+1.0), noiseAt(key+2.0), noiseAt(key+3.0)));
    velocity += ray.xy / max(length(ray), 0.00001) * mix({n(self.radial[0])}, {n(self.radial[1])}, noiseAt(key+9.0));"""
        projection = f"""vec2 offset = sprite + travel + {_vec(self.offset,2)};
    gl_Position.xy += offset * vec2(PROJ[0][0], PROJ[1][1]) * {n(self.scale)};"""
        cutoff = ''
        if self.plume:
            # Uniform parent scale cancels in the ratios. Only the seed bone is scaled.
            projection = f"""mat3 basis = mat3(WORLDVIEW);
#ifdef USE_SKINNING
    #ifdef NETEASE_SKINNING
        basis = basis * mat3(GetBoneMatForNetease(int(BONEID_0)));
    #elif defined(LARGE_VERTEX_SHADER_UNIFORMS)
        basis = basis * mat3(BONES[int(BONEID_0)]);
    #else
        basis = basis * mat3(BONE);
    #endif
#endif
    vec2 control = vec2(length(basis[0]), length(basis[1])) / max(length(basis[2]), 0.00001);
    float packedX = control.x * 16.0;
    float live = floor(packedX * 0.25);
    float dx = clamp(packedX - live * 4.0 - 2.0, -1.0, 1.0);
    float angleYZ = (control.y - 2.0) * 3.14159265;
    vec3 rise = vec3(dx, vec2(cos(angleYZ), sin(angleYZ)) * sqrt(max(0.0, 1.0 - dx*dx)));
    vec3 delta = rise * travel.y + vec3(sprite + vec2(travel.x, 0.0) + {_vec(self.offset,2)}, 0.0);
    gl_Position += PROJ * vec4(delta * {n(self.scale)}, 0.0);"""
            cutoff = ' * step(lane + 0.5, live)'
        vertex = f"""// __multiversion__
#include "entityVertexUtil.h"
#include "uniformPerFrameConstants.h"
varying vec4 particleColor;
highp float noiseAt(highp float key) {{
    return fract(sin(key * 12.9898) * 43758.5453);
}}
void main() {{
    POS4 origin, normal;
    getEntitySpacePositionAndNormal(origin, normal);
    highp float slot = floor(TEXCOORD_0.x * {n(self.count)} + 0.125);
    vec2 corner = vec2(TEXCOORD_0.x * {n(2*self.count)} - 2.0 * slot, TEXCOORD_0.y);
    uv = corner;
    highp float births = TIME * {n(self.rate)};
    highp float lane = floor(slot / {n(self.batch)});
    highp float key = mod((floor(births) - lane) * {n(self.batch)} + mod(slot, {n(self.batch)}),
                          {n(210*self.rate*self.batch)});
    float age = (lane + fract(births)) / {n(self.rate)};
    float duration = mix({n(self.min_age)}, {n(self.lifetime)}, noiseAt(key + 41.0));
    float life = max(1.0 - age / duration, 0.0);
    float angle = 6.2831853 * noiseAt(key) + age * {n(self.spin)};
    mat2 spin = mat2(cos(angle), sin(angle), -sin(angle), cos(angle));
    vec2 sprite = spin * (corner * 2.0 - 1.0) * mix({n(self.end_size)}, {n(self.size)}, life);
    vec2 jitter = vec2(noiseAt(key + 13.0), noiseAt(key + 26.0)) * 2.0 - 1.0;
    vec2 velocity = {_vec(self.velocity,2)} + jitter * {_vec(self.spread,2)};
    {burst}
    vec2 acc = {_vec(self.acceleration,2)};
    {travel}
    gl_Position = WORLDVIEWPROJ * origin;
    {projection}
    particleColor = mix({_vec(self.end,4)}, {_vec(self.start,4)}, pow(vec4(life), {_vec(self.power,4)}));
    particleColor *= step(age, duration){cutoff};
}}
"""
        fragment = """// __multiversion__
#include "uniformPerFrameConstants.h"
#include "entityFragmentUtil.h"
LAYOUT_BINDING(0) uniform sampler2D TEXTURE_0;
varying vec4 particleColor;
void main() {
    gl_FragColor = texture2D(TEXTURE_0, uv) * particleColor;
}
"""
        return vertex.replace('    \n', '\n'), fragment

    def resources(self, material):
        if not re.fullmatch('[a-z][a-z0-9_]*', material):
            raise ValueError('Invalid shader name')
        name = 'shaders/' + material
        desc = {'vertexShader': name + '.vertex', 'fragmentShader': name + '.fragment',
                '+states': ['DisableCulling', 'DisableDepthWrite']}
        if self.additive:
            desc.update(blendSrc='SourceAlpha', blendDst='One')
        vertex, fragment = self.shaders()
        return {material + ':entity_alphablend_nocolor': desc}, {
            'shaders/glsl/' + material + '.vertex': vertex,
            'shaders/glsl/' + material + '.fragment': fragment}


class NativeEffects:
    """Build lossless Bedrock event graphs. MoLang is evaluated by the client, never by Python."""

    def __init__(self, documents=()):
        self.effects = {}
        for document in documents:
            self.add(document)

    def add(self, document):
        effect = document['particle_effect']
        name = effect['description']['identifier']
        if name in self.effects:
            raise ValueError('Duplicate effect: ' + name)
        self.effects[name] = deepcopy(document)
        return name

    def _effect(self, name):
        return self.effects[name]['particle_effect']

    def component(self, name, component, settings):
        """Install any native component, keeping expressions, curves and nested arrays unchanged."""
        self._effect(name)['components']['minecraft:' + component] = deepcopy(settings)
        return self

    def event(self, name, key, node):
        self._effect(name).setdefault('events', {})[key] = deepcopy(node)
        return self

    def child(self, name, key, child, kind='emitter', pre_effect_expression=None):
        spawn = {'type': kind, 'effect': child}
        if pre_effect_expression is not None:
            spawn['pre_effect_expression'] = pre_effect_expression
        return self.event(name, key, {'particle_effect': spawn})

    def collision(self, name, event=None, min_speed=2., **properties):
        if event:
            properties['events'] = [{'event': event, 'min_speed': min_speed}]
        return self.component(name, 'particle_motion_collision', properties)

    def _children(self, node, external):
        if isinstance(node, list):
            for part in node:
                yield from self._children(part, external)
        elif isinstance(node, dict):
            if 'particle_effect' in node:
                spawn = node['particle_effect']
                kind = spawn['type']
                if kind not in ('emitter', 'emitter_bound', 'particle', 'particle_with_velocity'):
                    raise ValueError('Unknown child type: ' + kind)
                child = spawn['effect']
                if child not in self.effects:
                    if child not in external and not child.startswith('minecraft:'):
                        raise ValueError('Missing child: ' + child)
                else:
                    if kind in ('particle', 'particle_with_velocity') and (
                            'minecraft:emitter_rate_manual' not in self._effect(child)['components']):
                        raise ValueError('Child requires manual rate: ' + child)
                    yield child
            for key in ('sequence', 'randomize'):
                if key in node:
                    yield from self._children(node[key], external)

    def bundle(self, roots=None, external=()):
        """Return a copy of reachable resource documents, reporting broken links before export."""
        output = {}
        visiting = set()

        def visit(name):
            if name in visiting:
                raise ValueError('Recursive child effect: ' + name)
            if name in output:
                return
            visiting.add(name)
            effect = self._effect(name)
            events = effect.get('events', {})

            def check(keys):
                for key in keys if isinstance(keys, list) else [keys]:
                    if key not in events:
                        raise ValueError('Missing event %s in %s' % (key, name))

            for component, settings in effect['components'].items():
                if component in ('minecraft:particle_lifetime_events', 'minecraft:emitter_lifetime_events'):
                    for key in ('creation_event', 'expiration_event'):
                        if key in settings:
                            check(settings[key])
                    for key in ('timeline', 'travel_distance_events'):
                        for names in settings.get(key, {}).values():
                            check(names)
                    for entry in settings.get('looping_travel_distance_events', []):
                        check(entry['event'])
                if component == 'minecraft:particle_motion_collision':
                    hits = settings.get('events', [])
                    for hit in hits if isinstance(hits, list) else [hits]:
                        check(hit['event'])
            for node in events.values():
                for child in self._children(node, external):
                    visit(child)
            visiting.remove(name)
            output[name] = deepcopy(self.effects[name])

        for name in self.effects if roots is None else roots:
            visit(name)
        return output


def _range(value):
    if isinstance(value, str):
        match = re.fullmatch(r'\s*math\.random\(\s*([+\-\d.eE]+)\s*,\s*([+\-\d.eE]+)\s*\)\s*', value)
        if not match:
            raise ValueError('Unsupported MoLang range: ' + value)
        low, high = map(float, match.groups())
        if not low <= high or not isfinite(low) or not isfinite(high):
            raise ValueError('Invalid random range')
        return low, high
    return (float(_num(value)),) * 2


def point_motion(document, *, size, rate=None, **style):
    """Extract point motion only. Explicitly set visual curves and the repeat rate of bursts."""
    effect = document['particle_effect']
    comp = {k.split(':')[-1]: v for k, v in effect['components'].items()}
    if any(effect.get('events', {}).values()) or effect.get('curves') or any(
            key.endswith('_events') for key in comp):
        raise ValueError('Use native execution for particle events and curves')
    local = comp.get('emitter_local_space', {})
    if (local.get('position') is not True or local.get('rotation') is not True or
            local.get('scale') or local.get('velocity')):
        raise ValueError('This hand shader requires local position and rotation without velocity or scale')
    if 'emitter_shape_point' not in comp or 'particle_motion_dynamic' not in comp or any(
            k in comp for k in ('particle_motion_collision', 'particle_motion_parametric')):
        raise ValueError('Use a native backend for collisions or non-point motion')
    if 'emitter_rate_instant' in comp:
        batch = comp['emitter_rate_instant']['num_particles']
        if rate is None:
            raise ValueError('Specify a repeat rate for instantaneous bursts')
    else:
        batch = 1
        if rate is None:
            rate = comp['emitter_rate_steady']['spawn_rate']
    motion = comp['particle_motion_dynamic']
    point = comp['emitter_shape_point']
    low, high = _range(comp['particle_lifetime_expression']['max_lifetime'])
    slow, fast = _range(comp.get('particle_initial_speed', 0.))
    direction = point.get('direction')
    style.setdefault('radial', (slow, fast))
    if direction is not None:
        if not isinstance(direction, (list, tuple)) or len(direction) != 3:
            raise ValueError('Expected three direction components')
        style.setdefault('direction', tuple(zip(*map(_range, direction))))
    for field, value in [('acceleration', motion.get('linear_acceleration', [0,0,0])),
                         ('offset', point.get('offset', [0,0,0]))]:
        if len(value) != 3 or value[2] != 0:
            raise ValueError('Cannot project Z motion into a hand billboard')
        style.setdefault(field, tuple(value[:2]))
    style.setdefault('drag', motion.get('linear_drag_coefficient', 0.))
    params = effect['description']['basic_render_parameters']
    style.setdefault('additive', params['material'] == 'particles_add')
    return Profile(rate, high, size, batch=batch, min_lifetime=low, **style)


def attach(description, alias, material, texture, geometry, controller, condition):
    """Register one pass, leaving other aliases and existing controllers intact."""
    entries = (('materials', material), ('textures', texture), ('geometry', geometry))
    if any(alias in description[k] for k, _ in entries) or any(
            controller == c or (isinstance(c, dict) and controller in c)
            for c in description['render_controllers']):
        raise ValueError('Duplicate attachment')
    for key, value in entries:
        description[key][alias] = value
    description['render_controllers'].append({controller: condition})
    return {'geometry': 'Geometry.' + alias, 'materials': [{'*': 'Material.' + alias}],
            'textures': ['Texture.' + alias]}


def locator_controller(effect, locator, condition):
    """Only for explicitly enabled platforms with attachable particle support."""
    return {'initial_state': 'idle', 'states': {
        'idle': {'transitions': [{'burning': condition}]},
        'burning': {'particle_effects': [{'effect': effect, 'locator': locator}],
                    'transitions': [{'idle': '!(' + condition + ')'}]}}}
