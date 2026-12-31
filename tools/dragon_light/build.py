"""Build versioned ShaderSDK source projects outside the active resource pack."""
import argparse
import json
import sys
from pathlib import Path
from textwrap import indent

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from jin_netease_lib import depth_light, lighting

GLSL = ROOT / 'resources/jin_depth_light.fragment'


def properties():
    return [depth_light.dragon_slot(group, slot)
            for group in range(depth_light.STAGE_COUNT)
            for slot in range(len(depth_light.SLOTS))]


def kernel_code():
    source = GLSL.read_text(encoding='utf-8')
    kernel = source[source.index('highp float radialIntegral'):source.index('void main()')]
    return kernel.replace('highp ', '')


def illuminate(sky, color):
    body = [f'vec3 response = surfaceResponse({color});', 'vec3 normal = vec3(0.0);']
    if not sky:
        body.extend([
            'vec3 plane = cross(dFdx(point), dFdy(point));',
            'normal = plane * inversesqrt(max(dot(plane, plane), 0.000000000001));',
            'if (dot(point, normal) > 0.0) normal = -normal;',
        ])
    body.append('vec3 remaining = vec3(1.0);')
    for group in range(depth_light.STAGE_COUNT):
        colors = depth_light.dragon_slot(group, depth_light.CAPACITY)
        source, axis = (depth_light.dragon_slot(group, slot) for slot in range(2))
        body.append(f'if ({source}.w < 0.0) {{')
        body.append(f'    remaining *= 1.0 - beamContribution({source}, {axis}, {colors}, response, point, normal, ray, surfaceDistance);')
        body.append('} else {')
        for slot, channel in enumerate('xy'):
            position = depth_light.dragon_slot(group, slot)
            volume = 'zw'[slot]
            body.append(f'    remaining *= 1.0 - contribution({position}, {colors}.{channel}, {colors}.{volume}, '
                        'response, point, normal, ray, surfaceDistance);')
        body.append('}')
    return body


def shader_code(root):
    sky = root in ('Sky', 'EndSky')
    body = [
        'vec3 point = worldPosition - JinEye.xyz;',
        'float distanceFromEye = max(length(point), 0.00001);',
        'vec3 ray = point / distanceFromEye;',
        'float surfaceDistance = %s;' % ('0.0' if sky else 'distanceFromEye'),
    ]
    body.extend(illuminate(sky, 'surfaceOutput.Albedo'))
    body.append('surfaceOutput.Albedo += (1.0 - surfaceOutput.Albedo) * (1.0 - remaining);')
    return (kernel_code() + 'void JinSurface(vec2 uv, vec3 worldPosition, inout StandardSurfaceOutput surfaceOutput) {\n'
            + indent('\n'.join(body), '    ') + '\n}')


def post_code():
    return kernel_code() + """
void JinPost(PostFxInput inputData, inout FragmentOutput outputData) {
    vec2 coord = inputData.uv;
    outputData.Color0 = texture2D(SceneColor, coord);
    if (JinClip.x <= 0.0) return;
    float rawDepth = texture2D(SceneDepth, coord).r;
    float depth = JinClip.z > 0.5 ? 1.0 - rawDepth : rawDepth;
    if (depth <= 0.0) return;
    vec2 ndc = vec2(coord.x * 2.0 - 1.0, 1.0 - coord.y * 2.0);
    vec2 viewXY = (ndc + JinProjection.zw) * JinProjection.xy;
    vec3 direction = JinRight.xyz * viewXY.x + JinUp.xyz * viewXY.y - JinBack.xyz;
    vec3 ray = normalize(direction);
    float viewDepth = JinClip.x * JinClip.y / mix(JinClip.y, JinClip.x, depth);
    vec3 point = direction * viewDepth;
    float surfaceDistance = depth < 1.0 ? length(point) : 0.0;
""" + indent('\n'.join(illuminate(False, 'outputData.Color0.rgb')), '    ') + """
    outputData.Color0.rgb += (1.0 - outputData.Color0.rgb) * (1.0 - remaining);
}"""


def shader(version, root):
    name = depth_light.dragon_project(version) + root
    slots = properties()
    if root == 'Post':
        heading = f'CustomPostEffect "{name}"'
        options = '[Option] EntryPoint: "JinPost"\n        [FragmentOutput:vec4] Color0'
        declarations = ['[Sampler:2D] SceneColor', '[Sampler:2D] SceneDepth']
        slots.extend(depth_light.CAMERA_SLOTS)
        code = post_code()
    else:
        heading = f'CustomSurfaceShader "{name}" : "{root}"'
        options = '[Option] EntryPoint: "JinSurface"'
        declarations = ['[Vector, BuiltIn: "MinecraftCameraPosition"] JinEye']
        code = shader_code(root)
    declarations.extend(f'[Vector, Exposed: "{slot}"] {slot} : (0.0, 0.0, 0.0, 0.0)' for slot in slots)
    return f'''{heading}
{{
    Declaration
    {{
        {options}
    }}
    Properties
    {{
{indent(chr(10).join(declarations), '        ')}
    }}
    Code
    {{
{indent(code, '        ')}
    }}
}}
'''


def build(version, output):
    name = depth_light.dragon_project(version)
    folder = output / name
    shaders = folder / 'CSS'
    shaders.mkdir(parents=True, exist_ok=True)
    (folder / 'textures').mkdir(exist_ok=True)
    filenames = []
    roots = ('Post',) if version == '3.11' else depth_light.DRAGON_ROOTS
    for root in roots:
        extension = '.dragonpostfx' if root == 'Post' else '.dragonsurf'
        filename = (name + root).lower() + extension
        (shaders / filename).write_bytes(shader(version, root).encode('utf-8'))
        filenames.append(filename)
    project = {'SurfaceShader': {'Name': name, 'CSS': filenames, 'Textures': [], 'Version': ''}}
    manifest = folder / (name.lower() + '.cssproject.json')
    manifest.write_bytes((json.dumps(project, indent=2) + '\n').encode('utf-8'))
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sdk', choices=depth_light.SDK_VERSIONS, default=lighting.SHADER_SDK_VERSION)
    args = parser.parse_args()
    print(build(args.sdk, ROOT / 'build/jin-dragonsurf' / args.sdk / 'source'))
