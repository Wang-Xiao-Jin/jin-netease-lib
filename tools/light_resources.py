"""Package OpenGL lighting over a complete host post-process configuration."""
import argparse
import json
import re
import sys
from copy import deepcopy
from pathlib import Path

if __package__:
    from .package import write_archive
else:
    from package import write_archive

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from jin_netease_lib import depth_light

STACK = "graphics_settings/post_process.json"
MATERIALS = "materials/postprocess.material"
NATIVE = {"bloom", "lensflare", "depthoffield", "gaussianblur", "coloradjustment",
          "vignette", "lensstain", "oldtv", "scanmap"}


def encode(data):
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def light_bindings(material=depth_light.MATERIAL):
    """Return this light's material and ordered stages for host sync and lock checks."""
    if not re.fullmatch("[a-z][a-z0-9_]*", material):
        raise ValueError("Expected a lowercase material identifier")
    source = ROOT / "resources"
    definition = json.loads((source / "material.json").read_text(encoding="utf-8"))
    definition["fragmentShader"] = "shaders/" + material + ".fragment"
    template = json.loads((source / "stage.json").read_text(encoding="utf-8"))
    template["pass_array"][0]["material"] = material
    order = list(depth_light.stage_names(material))
    stages = [dict(deepcopy(template), name=name) for name in order]
    return {"order": order, "stages": stages, "material": definition}


def resources(base, material=depth_light.MATERIAL):
    bindings = light_bindings(material)
    stack = json.loads((base / STACK).read_text(encoding="utf-8-sig"))
    definitions = json.loads((base / MATERIALS).read_text(encoding="utf-8-sig"))
    order, passes = stack["render_order"], stack["process_array"]
    names = [stage["name"] for stage in passes]
    if not NATIVE.issubset(order) or not NATIVE.issubset(names):
        raise ValueError("Use a complete host stack with all nine native stages")
    if len(order) != len(set(order)) or len(names) != len(set(names)) or set(order) != set(names):
        raise ValueError("Duplicate or unmatched post-process stage")
    for stage in passes:
        for render_pass in stage.get("pass_array", []):
            if render_pass["material"].split(".")[0] not in definitions:
                raise ValueError("Missing material: " + render_pass["material"])
    source = ROOT / "resources"
    shader = "shaders/glsl/" + material + ".fragment"
    data = (source / "jin_depth_light.fragment").read_bytes()
    if (base / shader).exists() and (base / shader).read_bytes() != data:
        raise ValueError("Shader conflict: " + shader)
    definition = bindings["material"]
    if material in definitions and definitions[material] != definition:
        raise ValueError("Material conflict: " + material)
    definitions[material] = definition
    existing = {stage["name"]: stage for stage in passes}
    for stage in bindings["stages"]:
        name = stage["name"]
        if name in order or name in existing:
            if name not in order or existing.get(name) != stage:
                raise ValueError("Stage conflict: " + name)
            continue
        order.append(name)
        passes.append(stage)
    return {STACK: encode(stack), MATERIALS: encode(definitions), shader: data}


def build(base, output, material=depth_light.MATERIAL):
    write_archive(output, resources(base, material))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True, help="Complete resource pack for the target version")
    parser.add_argument("--material", default=depth_light.MATERIAL)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.base, args.output, args.material)
