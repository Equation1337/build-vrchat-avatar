"""Read-only audit of paired eye export and independent single-bone measurements."""
import argparse
import hashlib
import json
import math
import sys
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def number(v, name):
    require(type(v) in (int, float) and math.isfinite(v) and v >= 0, name)
    return v


def check(export, motion, meshes=('Eyeball.L', 'Eyeball.R'), bones=('Eye.L', 'Eye.R'),
          head='Head', tolerance=1e-5, min_motion=1e-4, fbx=None):
    require(len(set(meshes)) == len(set(bones)) == 2, 'expected distinct left/right IDs')
    require(number(min_motion, 'min_motion') > number(tolerance, 'tolerance'), 'motion threshold too low')
    require(export['pass'] is True and export['errors'] == [], 'failed export')
    if fbx is not None:
        h = hashlib.sha256()
        with Path(fbx).open('rb') as stream:
            for data in iter(lambda: stream.read(1024 * 1024), b''):
                h.update(data)
        require(h.hexdigest() == export['fbx_sha256'], 'wrong FBX')
    hits, leakage, mismatch = [], [], []
    for side, mesh, bone in zip('LR', meshes, bones):
        for stage in ('input', 'roundtrip'):
            model = export[stage]
            gaze = model['linked_gaze'][mesh]
            require(gaze['bone'] == bone and model['bones'][bone] == head, stage+' eye parent '+side)
            require(gaze['rigid_vertices'] == model['meshes'][mesh]['vertices'] > 0, stage+' weights '+side)
            for direction in ('Up', 'Down', 'Left', 'Right'):
                key = 'eyeLook'+direction+'Both'
                require(number(gaze['travel_world'][key], key) >= min_motion, stage+' inactive '+key)
        for direction in ('Up', 'Down', 'Left', 'Right'):
            key = side+'eyeLook'+direction+'Both'
            probe = motion['eyes'][key]
            moved = probe['moved_m']
            require(set(meshes) <= set(moved) and len(moved) >= 3, key+' missing control meshes')
            require(set(moved) <= set(export['roundtrip']['meshes']), key+' unknown mesh')
            hits.append(number(moved[mesh], key))
            leakage.append(max(number(v, key) for k, v in moved.items() if k != mesh))
            mismatch.append(number(probe['error_m'], key))
            require(hits[-1] >= min_motion, key+' inactive eye')
            require(leakage[-1] <= tolerance, key+' motion leaked into another mesh')
            require(mismatch[-1] <= tolerance, key+' bone/key endpoint mismatch')
    return dict(probes=len(hits), min_motion_m=min(hits), max_leak_m=max(leakage),
                max_endpoint_error_m=max(mismatch), fbx_hash_checked=fbx is not None)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('export', type=Path)
    parser.add_argument('motion', type=Path)
    parser.add_argument('--fbx', type=Path)
    parser.add_argument('--meshes', nargs=2, default=['Eyeball.L', 'Eyeball.R'])
    parser.add_argument('--bones', nargs=2, default=['Eye.L', 'Eye.R'])
    parser.add_argument('--head', default='Head')
    parser.add_argument('--tolerance', type=float, default=1e-5)
    parser.add_argument('--min-motion', type=float, default=1e-4)
    options = vars(parser.parse_args())
    try:
        for field in ('export', 'motion'):
            options[field] = json.loads(options[field].read_text(encoding='utf-8-sig'))
        print(json.dumps(check(**options), indent=2))
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        sys.exit('FAIL: '+str(exc))
