"""Compile generated shader functions with a synthetic GLSL host, not RenderDragon."""
import math
import struct
import sys
from pathlib import Path

import moderngl

import build
from build import depth_light, lighting

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check_depth_light import BASE, FAR, NEAR, VERTEX


class Camera:
    yaw = 0.
    reversed_depth = False

    def GetProjectionMatrix(self):
        return ((1., 0., 0., 0.), (0., 1., 0., 0.),
                (0., 0., 1. if self.reversed_depth else -1., 0.), (0., 0., -1., 0.))

    def GetViewMatrix(self):
        cosine, sine = math.cos(self.yaw), math.sin(self.yaw)
        return ((cosine, 0., sine, 0.), (0., 1., 0., 0.),
                (-sine, 0., cosine, 0.), (0., 0., 0., 1.))

    def GetNearFarPlane(self):
        return NEAR, FAR


def check_post(context):
    header = """#version 330
#define texture2D texture
struct PostFxInput { vec2 uv; };
struct FragmentOutput { vec4 Color0; };
in vec2 uv;
out vec4 result;
uniform sampler2D SceneColor;
uniform sampler2D SceneDepth;
"""
    slots = build.properties() + list(depth_light.CAMERA_SLOTS)
    declarations = ''.join(f'uniform vec4 {slot};\n' for slot in slots)
    main = """
void main() {
    FragmentOutput outputData;
    JinPost(PostFxInput(uv), outputData);
    result = outputData.Color0;
}
"""
    shader = context.program(vertex_shader=VERTEX, fragment_shader=header + declarations + build.post_code() + main)
    triangle = context.vertex_array(shader, [])
    target = context.simple_framebuffer((3, 3), components=4, dtype='f4')
    target.use()
    color = context.texture((1, 1), 4, struct.pack('4f', BASE, BASE, BASE, 0.375), dtype='f4')
    depth = context.texture((1, 1), 1, dtype='f4')
    color.use(0)
    depth.use(1)
    shader['SceneColor'] = 0
    shader['SceneDepth'] = 1
    camera = Camera()

    def write(materials, changes):
        assert materials == ('JinLight311Post',)
        for slot, value in changes.items():
            shader[slot] = value
        return True

    def sample(distance):
        value = 1. if distance is None else FAR * (distance - NEAR) / (distance * (FAR - NEAR))
        depth.write(struct.pack('f', 1. - value if camera.reversed_depth else value))
        triangle.render(vertices=3)
        pixel = target.read(viewport=(1, 1, 1, 1), components=4, dtype='f4')
        red, green, blue, alpha = struct.unpack('4f', pixel)
        assert alpha == 0.375 and red == green == blue
        return (red - BASE) / (1. - BASE)

    renderer = depth_light.DragonLights('3.11', write, camera)
    light = lighting.Light(lighting.Profile(5., 1., .25, 1., 0xffffff), (0., 0., -10.), 0., None)
    for reverse in (False, True):
        camera.reversed_depth = reverse
        for angle in (0., math.pi / 2.):
            camera.yaw = angle
            light.position = (10. * math.sin(angle), 0., -10. * math.cos(angle))
            assert renderer.render([light], (0., 0., 0.), 0., 0.25)
            assert sample(3.) == 0. and sample(10.) > 0.999
            assert abs(sample(None) - (1. - math.exp(-0.25))) < 1e-4
            assert renderer.render([light], (0., 0., 0.), 0., 0.)
            assert abs(sample(11.) - .75) < 1e-4
    camera.yaw = 0.
    light.position = (0., 0., -2.)
    light.beam = lighting.Beam((0., 0., -1.), 8., 0., 3., .4)
    assert renderer.render([light], (0., 0., 0.), 0., .25)
    assert sample(1.) == 0. and sample(None) > 0. and sample(4.) > .5
    renderer.clear()
    assert sample(10.) == 0.
    print('JinLight311: depth, reversed depth, rotation, volume, cleanup passed')
    for resource in (triangle, shader, color, depth, target):
        resource.release()


def program(context, root):
    header = """#version 330
struct StandardSurfaceOutput { vec3 Albedo; float Alpha; };
in vec2 uv;
out vec4 result;
uniform vec4 JinEye;
uniform vec3 surfaceOrigin;
uniform float distanceFromCamera;
"""
    declarations = ''.join(f'uniform vec4 {name};\n' for name in build.properties())
    main = """
void main() {
    StandardSurfaceOutput surface = StandardSurfaceOutput(vec3(JIN_BASE), 0.375);
    vec3 point = surfaceOrigin + vec3(uv - 0.5, -distanceFromCamera);
    JinSurface(uv, point, surface);
    result = vec4(surface.Albedo, surface.Alpha);
}
"""
    declarations += f'#define JIN_BASE {BASE}\n'
    return context.program(vertex_shader=VERTEX, fragment_shader=header + declarations + build.shader_code(root) + main)


def check(context, version):
    project = depth_light.dragon_project(version)
    programs = {project + root: program(context, root) for root in depth_light.DRAGON_ROOTS}
    triangles = {name: context.vertex_array(shader, []) for name, shader in programs.items()}
    target = context.simple_framebuffer((3, 3), components=4, dtype='f4')
    target.use()
    eye = (17., 64., -28.)
    for shader in programs.values():
        shader['JinEye'] = eye + (1.,)
        shader['surfaceOrigin'] = eye

    def write(materials, changes):
        for name in materials:
            for slot, value in changes.items():
                programs[name][slot] = value
        return True

    def sample(root, distance):
        name = project + root
        programs[name]['distanceFromCamera'] = distance
        triangles[name].render(vertices=3)
        data = target.read(viewport=(1, 1, 1, 1), components=4, dtype='f4')
        red, green, blue, alpha = struct.unpack('4f', data)
        assert alpha == 0.375 and red == green == blue
        return (red - BASE) / (1. - BASE)

    renderer = depth_light.DragonLights(version, write)
    light = lighting.Light(lighting.Profile(5., 1., .25, 1., 0xffffff), (17., 64., -38.), 0., None)
    assert renderer.render([light], eye, 0., 0.25)
    peak = 1. - math.exp(-0.25)
    for root in ('Terrain', 'Actor'):
        assert sample(root, 3.) == 0.
        assert sample(root, 10.) > 0.999
        assert abs(sample(root, 20.) - peak) < 1e-4
    for root in ('Sky', 'EndSky'):
        assert abs(sample(root, 20.) - peak) < 1e-4
    assert renderer.render([light], eye, 0., 0.)
    assert abs(sample('Actor', 11.) - .75) < 1e-4
    light.position = (27., 64., -38.)
    assert renderer.render([light], eye, 0., 0.25)
    assert sample('Terrain', 10.) == 0.
    light.position = eye
    assert renderer.render([light], eye, 0., 0.25)
    assert abs(sample('Sky', 20.) - (1. - math.exp(-0.125))) < 1e-4
    light.position = (15., 64., -38.)
    light.beam = lighting.Beam((1., 0., 0.), 4., .1, .1, .4)
    assert renderer.render([light], eye, 0., .25)
    assert sample('Actor', 3.) == 0. and sample('Terrain', 10.) > .999 and sample('Sky', 20.) > .1
    renderer.clear()
    assert all(sample(root, 10.) == 0. for root in depth_light.DRAGON_ROOTS)
    print(f'{project}: visibility, motion, attenuation, volume, cleanup passed')
    for resource in [*triangles.values(), *programs.values(), target]:
        resource.release()


if __name__ == '__main__':
    with moderngl.create_standalone_context(require=330) as renderer:
        print(renderer.info['GL_RENDERER'])
        check(renderer, '3.10')
        check_post(renderer)
