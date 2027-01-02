"""Offline ItemInHand CSS probes. Never register this project as an active resource pack."""
import argparse
import json
from pathlib import Path
import re
from textwrap import indent

# The surface API cannot expand skinned vertices. This probe shades ONLY an existing
# UV domain on an isolated test item. It must never target a live item's body mesh.
SURFACE = """void JinHand(vec2 uv, vec3 worldPosition, inout StandardSurfaceOutput surfaceOutput) {
    if (getItemType() == str_hash("ITEM_ID")) {
        vec2 p = (uv - vec2(0.5, 0.125)) * vec2(0.15, 0.30);
        float births = JinHandTime * 15.0;
        vec4 result = vec4(0.0);
        for (int i = 7; i >= 0; --i) {
            float age = (float(i) + fract(births)) / 15.0;
            float life = max(1.0 - 2.0 * age, 0.0);
            float key = mod(floor(births) - float(i), 3150.0);
            float angle = 6.2831853 * fract(sin(key * 12.9898) * 43758.5453);
            vec2 delta = p - vec2(0.0, 0.48 * age - 0.012);
            vec2 q = vec2(dot(delta, vec2(cos(angle), sin(angle))),
                          dot(delta, vec2(-sin(angle), cos(angle))));
            float a = (0.1 + 0.9 * life) * (1.0 - step(0.03 * life, max(abs(q.x), abs(q.y))));
            vec3 color = vec3(0.5 + 0.5 * life, life * life, 0.0);
            result = vec4(a * color, a) + (1.0 - a) * result;
        }
        surfaceOutput.Albedo = result.rgb / max(result.a, 0.00001);
        surfaceOutput.Alpha = result.a;
    }
}"""
MARKER = """void JinHand(vec2 uv, vec3 worldPosition, inout StandardSurfaceOutput surfaceOutput) {
    if (getItemType() == str_hash("ITEM_ID")) {
        surfaceOutput.Albedo = vec3(1.0, 0.0, 1.0);
        surfaceOutput.Alpha = 1.0;
    }
}"""


def shader(item, marker=False):
    if not re.fullmatch(r'[a-z0-9_.-]+:[a-z0-9_./-]+', item):
        raise ValueError('Use a namespaced test item')
    body = (MARKER if marker else SURFACE).replace('ITEM_ID', item)
    prop = '' if marker else '[Float, Exposed: "JinHandTime"] JinHandTime : 0.0'
    return f"""CustomSurfaceShader "JinHandProbe" : "ItemInHand"
{{
    Declaration
    {{
        [Option] EntryPoint: "JinHand"
    }}
    Properties
    {{
{indent(prop, '        ')}
    }}
    Code
    {{
{indent(body, '        ')}
    }}
}}
"""


def build(directory, item, marker=False):
    code = shader(item, marker)
    directory.mkdir(parents=True, exist_ok=False)
    (directory / 'CSS').mkdir()
    (directory / 'textures').mkdir()
    (directory / 'CSS/jinhand.dragonsurf').write_text(code, encoding='utf-8')
    manifest = directory / 'jinhand.cssproject.json'
    project = {'SurfaceShader': {'Name': 'JinHandProbe', 'CSS': ['jinhand.dragonsurf'],
                                 'Textures': [], 'Version': ''}}
    manifest.write_text(json.dumps(project, indent=2) + '\n', encoding='utf-8')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--item', required=True)
    parser.add_argument('--marker', action='store_true')
    args = parser.parse_args()
    print(build(args.output, args.item, args.marker))
