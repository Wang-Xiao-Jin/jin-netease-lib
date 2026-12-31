"""Offline GPU check: uv run --no-project --with moderngl python tools/check_depth_light.py"""
import math
import struct
from pathlib import Path

import moderngl


SHADER = Path(__file__).resolve().parents[1] / 'resources/jin_depth_light.fragment'
SIZE = 129
NEAR, FAR = 0.1, 256.
WHITE = float(0xffffff)
BASE = 0.625
SOURCE = (0., 0., -10., 5.)
VERTEX = """#version 330
out vec2 uv;
void main() {
    uv = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(uv * 2.0 - 1.0, 0.0, 1.0);
}
"""
HEADER = """#version 330
#define LAYOUT_BINDING(slot)
#define texture2D texture
#define gl_FragColor result
in vec2 uv;
out vec4 result;
uniform mat4 PROJ;
uniform mat4 WORLDVIEW;
"""


def check(context, legacy):
    fragment = SHADER.read_text(encoding='utf-8')
    fragment = '\n'.join(line for line in fragment.splitlines() if not line.startswith('#include'))
    if legacy:
        fragment = fragment.replace('#if __VERSION__ >= 300', '#if 0')
    program = context.program(vertex_shader=VERTEX, fragment_shader=HEADER + fragment)
    triangle = context.vertex_array(program, [])
    target = context.simple_framebuffer((SIZE, SIZE), components=4, dtype='f4')
    target.use()
    color = context.texture((1, 1), 4, struct.pack('4f', BASE, BASE, BASE, 0.375), dtype='f4')
    depth = context.texture((1, 1), 1, dtype='f4')
    color.use(0)
    depth.use(2)
    program['TEXTURE_0'] = 0
    program['TEXTURE_2'] = 2
    program['PROJ'] = (1., 0., 0., 0., 0., 1., 0., 0.,
                       0., 0., -(FAR + NEAR) / (FAR - NEAR), -1.,
                       0., 0., -2. * FAR * NEAR / (FAR - NEAR), 0.)

    def sample(distance=None, source=SOURCE, volume=0.25, offset=0, yaw=0., packed=WHITE, raw=False, second=False, beam=None):
        cosine, sine = math.cos(yaw), math.sin(yaw)
        program['WORLDVIEW'] = (cosine, 0., -sine, 0., 0., 1., 0., 0., sine, 0., cosine, 0., 0., 0., 0., 1.)
        empty = (0., 0., 0., 0.)
        program['EXTRA_VECTOR1'] = empty if second else source
        program['EXTRA_VECTOR2'] = source if second else empty
        program['EXTRA_VECTOR3'] = (0., packed, 0., volume) if second else (packed, 0., volume, 0.)
        if beam:
            origin, axis, radius = beam
            program['EXTRA_VECTOR1'] = origin
            program['EXTRA_VECTOR2'] = axis
            program['EXTRA_VECTOR3'] = packed, .6, volume, radius
        value = 1. if distance is None else FAR * (distance - NEAR) / (distance * (FAR - NEAR))
        depth.write(struct.pack('f', value))
        triangle.render(vertices=3)
        pixel = target.read(viewport=(SIZE // 2 + offset, SIZE // 2, 1, 1), components=4, dtype='f4')
        red, green, blue, alpha = struct.unpack('4f', pixel)
        assert alpha == 0.375 and all(0. <= channel <= 1. for channel in (red, green, blue))
        return (red, green, blue) if raw else (red - BASE) / (1. - BASE)

    ray = ((-2., 0., -6., -4.), (1., 0., 0., .1), .1)
    spot = ((0., 0., -2., -8.), (0., 0., -1., 0.), 3.)
    assert sample(5., beam=ray) == sample(1., beam=spot) == 0.
    assert sample(6., beam=ray, volume=0.) > .999
    assert 0. < sample(5.92, beam=ray, volume=0.) < sample(6., beam=ray, volume=0.)
    assert sample(beam=ray) > .10 and sample(beam=ray, offset=30) == 0.
    assert sample(beam=spot) > 0. and sample(beam=spot, offset=30) == 0.
    assert sample(4., beam=spot, volume=0.) > sample(8., beam=spot, volume=0.) > 0.
    assert sample(11., beam=spot, volume=0.) == sample(4., beam=spot, volume=0., offset=25) == 0.
    grid_source = (-1., 0., -9., 5.)
    hard = float(10 << 18)
    soft = float(11 << 18)
    def grid_pixel(offset, setup):
        return sample(10., source=grid_source, volume=setup, offset=offset)
    assert abs(grid_pixel(1, hard) - grid_pixel(2, hard)) < 1e-5
    assert grid_pixel(2, hard) > grid_pixel(4, hard)
    assert grid_pixel(2, hard) > grid_pixel(3, soft) > grid_pixel(4, hard)
    assert abs(grid_pixel(1, float(14 << 18)) - grid_pixel(9, float(14 << 18))) < 1e-5
    assert sample(1., beam=spot, volume=float((34 << 18) + (16 << 12))) == 0.
    for offset in (0, 2, 5, 8, 11, 15, 18):
        continuous = sample(beam=spot, volume=(16. / 31.5) ** 2, offset=offset)
        for flags in (10, 11, 12, 13, 34, 35):
            pixelated = sample(beam=spot, volume=float((flags << 18) + (16 << 12)), offset=offset)
            assert abs(continuous - pixelated) < 1e-5
    peak = sample()
    assert abs(peak - (1. - math.exp(-0.25))) < 1e-4
    assert sample(volume=0.) == sample(3.) == sample(offset=45) == 0.
    assert sample(source=(0., 0., 10., 5.)) == 0.
    assert sample(source=(0., 0., -10., 0.)) == 0.
    assert 0. < sample(offset=30) < sample(offset=15) < peak
    assert abs(sample(20.) - peak) < 1e-4
    assert abs(sample(source=(10., 0., 0., 5.), yaw=math.pi / 2.) - peak) < 1e-4
    assert abs(sample(source=(0., 0., 0., 5.)) - (1. - math.exp(-0.125))) < 1e-4
    assert sample(7.) > sample(7., volume=0.)
    assert sample(10., volume=0.) > 0.999
    for step, expected in enumerate((1., .75, .40, .16, .04, 0.)):
        assert abs(sample(10. + step, volume=0.) - expected) < .001
    assert abs(sample(11., volume=0., second=True) - .75) < .001
    assert abs(sample(second=True) - peak) < 1e-4
    assert sample(10., volume=0., offset=33) == 0.
    assert sample(10., volume=0., offset=24) > 0.
    assert sample(packed=float(0xfc003f)) == 0.
    color.write(struct.pack('4f', .57, .04, .03, .375))
    red, green, blue = sample(10., volume=0., packed=15726476., raw=True)
    assert red > .9 and green < .22 and blue < .22
    color.write(struct.pack('4f', .08, .12, .04, .375))
    red, green, blue = sample(11., volume=0., packed=15726476., raw=True)
    assert green > .36 and green > blue * 1.8 and red > .3
    color.write(struct.pack('4f', BASE, BASE, BASE, .375))
    print('analytic' if legacy else 'inverse', 'sky=%.4f blocked=%.4f near=%.4f' %
          (peak, sample(3.), sample(11., volume=0.)))
    for resource in (triangle, program, target, color, depth):
        resource.release()


if __name__ == '__main__':
    renderer = moderngl.create_standalone_context(require=330)
    try:
        print(renderer.info['GL_RENDERER'])
        for mode in (False, True):
            check(renderer, mode)
    finally:
        renderer.release()
