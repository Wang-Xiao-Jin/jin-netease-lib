"""Exercise the distributed files outside the source checkout."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from package import build, runtime_files
from dragon_light.check_pack import check_pack
import light_resources


class PackageTest(unittest.TestCase):
    def test_dragon_pack_rejects_gl_even_when_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertRaises(ValueError, check_pack, root)
            (root / 'manifest.json').write_text('{}', encoding='utf-8')
            check_pack(root)
            stack = root / light_resources.STACK
            stack.parent.mkdir()
            stage = {'name': 'other_effect', 'pass_array': [{'material': 'native'}]}
            config = {'render_order': [], 'process_array': [stage]}
            stack.write_text(json.dumps(config), encoding='utf-8')
            check_pack(root)
            for material in ('jin_depth_light', 'custom_lamp'):
                stage['pass_array'].append({'material': material})
                stack.write_text(json.dumps(config), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, material):
                    check_pack(root, ['custom_lamp'])
                stage['pass_array'].pop()
            config['render_order'] = light_resources.light_bindings()['order']
            stack.write_text(json.dumps(config), encoding='utf-8')
            self.assertRaises(ValueError, check_pack, root)

    def test_namespaced_and_unprefixed(self):
        for ns in ("", "demo_scripts"):
            with tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / "runtime.zip"
                build(target, ns)
                self.assertRaises(FileExistsError, build, target, ns)
                dest = Path(tmp) / ns
                if ns:
                    dest.mkdir()
                    (dest / "__init__.py").touch()
                with ZipFile(target) as archive:
                    self.assertIn("jin_netease_lib/LICENSE", archive.namelist())
                    self.assertEqual({path: archive.read(path) for path in archive.namelist()}, runtime_files(ns))
                    archive.extractall(dest)
                module = (ns + "." if ns else "") + "jin_netease_lib"
                code = ("import sys; "
                        "from " + module + " import held_item, held_pose, held_particle, mount_camera; "
                        "assert not any('" + module + ".' + m in sys.modules for m in ('lighting', 'depth_light')); "
                        "assert mount_camera.space is held_particle.space; "
                        "assert held_particle.space.__name__ == '" + module + ".space'; "
                        "from " + module + " import runtime, picking, placement, model, lighting, depth_light; "
                        "assert lighting.DepthLights is depth_light.DepthLights")
                subprocess.check_call([sys.executable, "-E", "-B", "-c", code], cwd=tmp)

    def test_invalid_namespace(self):
        self.assertRaises(ValueError, build, None, "../outside")

    def test_bindings_are_independent_and_follow_runtime_order(self):
        bindings = light_resources.light_bindings("demo_light")
        order = list(light_resources.depth_light.stage_names("demo_light"))
        self.assertEqual(bindings["order"], order)
        self.assertEqual([stage["name"] for stage in bindings["stages"]], order)
        first, second = bindings["stages"][:2]
        first["pass_array"][0]["material"] = "override"
        self.assertEqual(second["pass_array"][0]["material"], "demo_light")

    def test_light_pack_preserves_host_and_rejects_missing_stages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stack = root / light_resources.STACK
            materials = root / light_resources.MATERIALS
            stack.parent.mkdir()
            materials.parent.mkdir()
            order = sorted(light_resources.NATIVE) + ['other_effect']
            stages = [{'name': name, 'pass_array': [{'material': 'existing'}]} for name in order]
            stack.write_text(json.dumps({'render_order': order, 'process_array': stages}), encoding='utf-8')
            materials.write_text('{"existing": {}}', encoding='utf-8')
            target = root / 'lights.zip'
            light_resources.build(root, target, 'demo_light')
            with ZipFile(target) as archive:
                self.assertIn('shaders/glsl/demo_light.fragment', archive.namelist())
                config = json.loads(archive.read(light_resources.STACK))
                definitions = json.loads(archive.read(light_resources.MATERIALS))
            self.assertIn('existing', definitions)
            bindings = light_resources.light_bindings('demo_light')
            self.assertEqual(definitions['demo_light'], bindings['material'])
            self.assertEqual(config['render_order'][len(order):], bindings['order'])
            self.assertEqual(config['process_array'][len(stages):], bindings['stages'])
            self.assertEqual(definitions['demo_light']['fragmentShader'], 'shaders/demo_light.fragment')
            self.assertEqual(config['render_order'][:len(order)], order)
            self.assertEqual(config['process_array'][:len(order)], stages)
            self.assertEqual(config['render_order'][-1], 'demo_light_v2_7')
            self.assertEqual(len(config['process_array']), len(order) + 8)
            self.assertEqual(json.loads(stack.read_bytes())['render_order'], order)
            self.assertRaises(FileExistsError, light_resources.build, root, target)
            self.assertRaises(ValueError, light_resources.resources, root, '../outside')
            self.assertRaises(ValueError, light_resources.resources, root, 'existing')
            order.remove('bloom')
            stack.write_text(json.dumps({'render_order': order, 'process_array': stages}), encoding='utf-8')
            self.assertRaises(ValueError, light_resources.resources, root)


if __name__ == "__main__":
    unittest.main()
