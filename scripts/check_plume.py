"""Audit one isolated, straight, X-mirrored skinned tail in rest space. Blender background only."""
import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils.kdtree import KDTree


def require(ok, message):
    if not ok:
        raise ValueError(message)


def audit(a, result):
    objects = bpy.context.scene.objects
    rig, obj = objects[a.rig], objects[a.mesh]
    require(rig.type == "ARMATURE" and obj.type == "MESH", "wrong object types")
    require([m.object for m in obj.modifiers if m.type == "ARMATURE"] == [rig], "wrong skin target")
    issues = result["issues"]
    bones = rig.data.bones
    chain = [bones[a.root]]
    while chain[-1].children:
        require(len(chain[-1].children) == 1, "split the branching chain before testing")
        chain.append(chain[-1].children[0])
    result["chain"] = [b.name for b in chain]
    if a.count and len(chain) != a.count:
        issues.append("chain length mismatch")
    if a.forbid_prefix:
        forbidden = tuple(a.forbid_prefix)
        residuals = [b.name for b in bones if b.name.startswith(forbidden)]
        for mesh in objects:
            if mesh.type != 'MESH' or not any(m.type == 'ARMATURE' and m.object == rig for m in mesh.modifiers):
                continue
            residuals.extend(mesh.name + '/' + g.name for g in mesh.vertex_groups if g.name.startswith(forbidden))
        result["residuals"] = residuals
        if residuals:
            issues.append("retired bone or group remains")
    points = np.asarray([list(p) for b in chain for p in (b.head_local, b.tail_local)], dtype=float)
    base = points[0]
    axis = points[-1] - base
    length = np.linalg.norm(axis)
    require(math.isfinite(length) and length > 0, "degenerate chain")
    axis /= length
    rel = (points-base) / length
    u = rel @ axis
    require(np.isfinite(u).all(), "nonfinite joint")
    axis_error = float(np.linalg.norm(rel-u[:, None]*axis, axis=1).max())
    gap = float(np.linalg.norm(rel[1:-1:2]-rel[2::2], axis=1).max(initial=0))
    center = float(np.max(np.abs(points[:, 0]))/length)
    result.update(axis_error=axis_error, midplane_error=center, joint_gap=gap, length_armature_units=float(length))
    if max(gap, center, axis_error) > a.eps or np.any(u[1::2] <= u[::2]):
        issues.append("disconnected, off-axis, reversed or off-center bone")
    verts = obj.data.vertices
    require(len(verts) > 0, "empty tail mesh")
    xyz = np.empty(3*len(verts), 'f')
    verts.foreach_get("co", xyz)
    matrix = np.asarray(rig.matrix_world.inverted() @ obj.matrix_world)
    xyz = (xyz.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]) / length
    require(np.isfinite(xyz).all(), "nonfinite geometry")
    tree = KDTree(len(verts))
    for i, v in enumerate(xyz):
        tree.insert(v, i)
    tree.balance()
    result["max_mirror_error"] = max(tree.find((-x, y, z))[2] for x, y, z in xyz)
    if result["max_mirror_error"] > a.eps:
        issues.append("no matching reflected vertex")
    names = {b.name: i for i, b in enumerate(chain)}
    groups = {g.index: names[g.name] for g in obj.vertex_groups if g.name in names}
    hits = [0]*len(chain)
    bad = 0
    for v in verts:
        w = sorted((groups[g.group], g.weight) for g in v.groups if g.group in groups and g.weight > 0)
        if (not w or abs(sum(k for _, k in w)-1.0) > 1e-4 or len(w) > a.influences
                or w[-1][0]-w[0][0]+1 != len(w)):
            bad += 1
        for i, _ in w:
            hits[i] += 1
    result.update(vertices=len(verts), direct_vertices=hits, bad_skin_vertices=bad)
    if bad or not all(hits):
        issues.append("tail weights missing, nonadjacent, unnormalized or over limit")
    t = (xyz-base/length) @ axis
    # Envelope along the axis. Keep silhouette outliers, since those are visible in the render.
    width = []
    for i in range(20):
        selected = np.abs(xyz[(t >= i/20) & (t < (i+1)/20), 0])
        width.append(float(selected.max())*2 if len(selected) else None)
    result["width_over_length"] = width
    if a.taper:
        if None in width:
            issues.append("empty sample bin; inspect sparse mesh manually")
        else:
            peak = max(width)
            require(peak > 0, "zero width")
            first, last = width[1]/peak, width[-2]/peak
            result["end_ratios"] = [first, last]
            if max(first, last) > a.taper:
                issues.append("broad root or blunt tip relative to widest section")


def main():
    require(bpy.app.background, "use a fresh Blender background process")
    p = argparse.ArgumentParser(description=__doc__)
    for flag in ("rig", "mesh", "root"):
        p.add_argument("--"+flag, required=True)
    p.add_argument('--count', type=int)
    p.add_argument('--fbx', type=Path)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--eps', type=float, default=1e-4)
    p.add_argument('--influences', type=int, default=4)
    p.add_argument('--taper', type=float)
    p.add_argument('--forbid-prefix', action='append', default=[])
    a = p.parse_args(sys.argv[sys.argv.index('--')+1:])
    require(0 < a.eps < 1 and a.influences > 0 and (a.count is None or a.count > 0), "invalid tolerance or count")
    require(a.taper is None or 0 < a.taper < 1, "taper must lie between 0 and 1")
    require(a.out.suffix.lower() == ".json" and not a.out.exists(), "choose a fresh JSON output")
    result = {"issues": [], "space": "armature rest, X=0, distances / chain length"}
    try:
        if a.fbx:
            require(a.fbx.suffix.lower() == '.fbx', "FBX input required")
            result["fbx_sha256"] = hashlib.sha256(a.fbx.read_bytes()).hexdigest()
            bpy.ops.wm.read_factory_settings(use_empty=True)
            bpy.ops.import_scene.fbx(filepath=str(a.fbx.resolve()), use_anim=False, ignore_leaf_bones=False)
        audit(a, result)
    except Exception as exc:
        result["issues"].append(str(exc) or type(exc).__name__)
        raise
    finally:
        result["pass"] = not result["issues"]
        with a.out.open('x', encoding='utf8') as f:
            json.dump(result, f, indent=2, allow_nan=False)
    require(result["pass"], str(result["issues"]))
    print("PASS", a.mesh, result["vertices"], "vertices,", len(result["chain"]), "bones")


if __name__ == "__main__":
    main()
