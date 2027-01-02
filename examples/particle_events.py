"""Return three resources for a native collision / MoLang / child-emitter contrast test."""
from copy import deepcopy

from tools.held_effects import NativeEffects


def probe():
    def point(name, color, size, speed, lifetime, count):
        return {'format_version': '1.10.0', 'particle_effect': {
            'description': {'identifier': 'jin_probe:' + name, 'basic_render_parameters': {
                'material': 'particles_blend', 'texture': 'textures/particle/particles'}},
            'components': {
                'minecraft:emitter_lifetime_once': {'active_time': .05},
                'minecraft:emitter_rate_instant': {'num_particles': count},
                'minecraft:emitter_shape_point': {'direction': [0, -1, 0]},
                'minecraft:particle_lifetime_expression': {'max_lifetime': lifetime},
                'minecraft:particle_initial_speed': speed,
                'minecraft:particle_motion_dynamic': {},
                'minecraft:particle_appearance_tinting': {'color': color},
                'minecraft:particle_appearance_billboard': {
                    'size': [size, size], 'facing_camera_mode': 'rotate_xyz',
                    'uv': {'texture_width': 128, 'texture_height': 128, 'uv': [0, 0], 'uv_size': [8, 8]}}
            }}}

    parent = point('drop', [1, .1, 0, 1], .17, 3.5, 1.7, 1)
    control = deepcopy(parent)
    control['particle_effect']['description']['identifier'] = 'jin_probe:control'
    expression = 'math.max(0.03, 0.19 * (1 - variable.particle_age / variable.particle_lifetime))'
    splash = point('splash', [0, 1, 1, 1], expression, 'math.random(1.4, 2.0)', .85, 14)
    graph = NativeEffects((parent, control, splash))
    graph.component('jin_probe:splash', 'emitter_shape_point', {
        'direction': ['math.random(-1,1)', 1, 'math.random(-1,1)']})
    graph.component('jin_probe:splash', 'particle_motion_dynamic', {'linear_acceleration': [0,-3,0]})
    graph.child('jin_probe:drop', 'impact', 'jin_probe:splash')
    graph.collision('jin_probe:drop', 'impact', collision_radius=.06, expire_on_contact=True)
    return graph.bundle()
