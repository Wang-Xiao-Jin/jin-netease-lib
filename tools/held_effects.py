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
            # Overlay RGB carries a signed view-space unit vector. Alpha is time since ignition.
            projection = f"""vec3 rise = OVERLAY_COLOR.rgb * 2.0 - 1.0;
    vec3 delta = rise * travel.y + vec3(sprite + vec2(travel.x, 0.0) + {_vec(self.offset,2)}, 0.0);
    gl_Position += PROJ * vec4(delta * {n(self.scale)}, 0.0);"""
            cutoff = ' * step(age, OVERLAY_COLOR.a)'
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
        if self.plume:
            desc['+defines'] = ['USE_OVERLAY']
        if self.additive:
            desc.update(blendSrc='SourceAlpha', blendDst='One')
        vertex, fragment = self.shaders()
        return {material + ':entity_alphablend_nocolor': desc}, {
            'shaders/glsl/' + material + '.vertex': vertex,
            'shaders/glsl/' + material + '.fragment': fragment}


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
