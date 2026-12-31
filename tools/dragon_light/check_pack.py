"""Reject static Jin OpenGL stages before mounting a RenderDragon test pack."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from jin_netease_lib import depth_light


def check_pack(pack, materials=()):
    if not (pack / 'manifest.json').is_file():
        raise ValueError('Missing resource pack manifest: ' + str(pack))
    stack = pack / 'graphics_settings/post_process.json'
    if not stack.exists():
        return
    config = json.loads(stack.read_text(encoding='utf-8-sig'))
    names = {depth_light.MATERIAL, *materials}
    stages = {stage for name in names for stage in depth_light.stage_names(name)}
    conflicts = stages.intersection(config.get('render_order', []))
    for process in config['process_array']:
        if process['name'] in stages:
            conflicts.add(process['name'])
        for entry in process.get('pass_array', []):
            if entry.get('material') in names:
                conflicts.add(entry['material'])
    if conflicts:
        raise ValueError('OpenGL lighting in %s: %s' % (stack, ', '.join(sorted(conflicts))))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packs', type=Path, nargs='+')
    parser.add_argument('--material', action='append', default=[])
    args = parser.parse_args()
    for pack in args.packs:
        try:
            check_pack(pack, args.material)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            parser.error('%s: %s' % (pack, error))
        print('No configured Jin OpenGL stages: %s' % pack)
