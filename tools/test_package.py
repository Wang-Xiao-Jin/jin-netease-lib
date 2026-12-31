"""Exercise the distributed files outside the source checkout."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from package import build
import light_resources


class PackageTest(unittest.TestCase):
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
                    archive.extractall(dest)
                module = (ns + "." if ns else "") + "jin_netease_lib"
                code = ("from " + module + " import runtime, picking, placement, model, lighting, depth_light; "
                        "assert lighting.DepthLights is depth_light.DepthLights")
                subprocess.check_call([sys.executable, "-E", "-B", "-c", code], cwd=tmp)

    def test_invalid_namespace(self):
        self.assertRaises(ValueError, build, None, "../outside")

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
