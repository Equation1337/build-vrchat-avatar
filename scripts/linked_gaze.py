"""Audit or build bilateral eye controls. Run in a clean background Blender process."""
import argparse
import json
from pathlib import Path
import sys

import bpy
import numpy as np

# Directions use the wearer's point of view. Values are left-eye, right-eye.
PAIRS = {
    "Up": ("UpLeft", "UpRight"),
    "Down": ("DownLeft", "DownRight"),
    "Left": ("OutLeft", "InRight"),
    "Right": ("InLeft", "OutRight"),
}
MAPPING = {"EyeLook"+key: "eyeLook"+direction+"Both"
           for direction, keys in PAIRS.items() for key in keys}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def xyz(key):
    a = np.empty((len(key.data), 3), dtype=np.float32)
    key.data.foreach_get("co", a.ravel())
    return a


def audit_gaze(mesh, create=False, eye_bones=None, vertical=(0,0,1), left=(1,0,0)):
    """Use world axes, not FBX object axes. Never change an authored key."""
    sk = mesh.data.shape_keys
    require(sk and sk.use_relative, "Expected relative shape keys on "+mesh.name)
    keys = sk.key_blocks
    base = xyz(keys[0])
    matrix = np.array(mesh.matrix_world.to_3x3(), dtype=float)
    up, side = np.array(vertical, float), np.array(left, float)
    require(abs(np.linalg.norm(up)-1)<1e-4 and abs(np.linalg.norm(side)-1)<1e-4
            and abs(up@side)<1e-4, "Define perpendicular unit vectors for up and character left")
    expect = {"Up":up, "Down":-up, "Left":side, "Right":-side}
    pending, report = {}, {}
    def delta(name):
        k = keys.get(name)
        require(k is not None, "Missing "+name+"; blink alone cannot drive gaze")
        require(k.relative_key==keys[0] and not k.vertex_group and not k.mute,
                "Resolve relative key, mute or mask before linking "+name)
        require(k.slider_min<=0 and k.slider_max>=1, "Invalid slider range for "+name)
        d = xyz(k)-base
        require(np.isfinite(d).all(), "Invalid shape "+name)
        return d
    def moved(d):
        return np.linalg.norm(d@matrix.T, axis=1)>1e-7
    blinks = [moved(delta("eyeBlink"+s)) for s in ("Left","Right")]
    require(all(b.any() for b in blinks), "Empty blink")
    masks = []
    if eye_bones:
        require(len(eye_bones)==2 and len(set(eye_bones))==2, "Expected two distinct eye bones")
        rig = mesh.find_armature()
        for name in eye_bones:
            group = mesh.vertex_groups.get(name)
            require(rig and name in rig.data.bones and group is not None,
                    "Missing eye bone or skin "+name)
            mask = np.array([any(g.group==group.index and g.weight>.999 for g in v.groups)
                             for v in mesh.data.vertices])
            require(mask.any(), "No rigid iris vertices for "+name)
            masks.append(mask)
    for direction, pair in PAIRS.items():
        name = "eyeLook"+direction+"Both"
        a,b = (delta("eyeLook"+n) for n in pair)
        eyes = [moved(a), moved(b)]
        require(all(t.any() for t in eyes) and not (eyes[0]&eyes[1]).any(),
                "Single-eye keys must have non-empty disjoint support for "+name)
        if name in keys:
            combined = delta(name)
        else:
            require(create, "Missing linked key "+name)
            combined = a+b
            pending[name] = base+combined
        require(np.array_equal(moved(combined),eyes[0]|eyes[1]), "Incorrect linked support "+name)
        counts, signed = [], []
        for i, (one, mask) in enumerate(zip((a,b), eyes)):
            if masks:
                require(np.array_equal(mask,masks[i]), "Gaze must move exactly the rigid iris group for "+name)
                require(not ((blinks[0]|blinks[1])&mask).any(), "Blink moves an iris vertex")
            projections = [(d[mask]@matrix.T@expect[direction]).mean() for d in (one,combined)]
            require(min(projections)>1e-7, "Wrong or stationary direction "+name)
            counts.append(int(mask.sum()))
            signed.append(float(projections[1]))
        report[name] = {"vertices_per_eye":counts, "signed_travel_world":signed,
                        "linked_from":list(pair), "created":name in pending}
    for name, val in pending.items():
        key = mesh.shape_key_add(name=name, from_mix=False)
        key.data.foreach_set("co",val.ravel())
        key.value = 0.0
    return report


def audit_spheres(meshes, rig, face, opt, imported=False):
    """Test real eyeballs on both sides of an FBX round trip, including bounds and rotations."""
    import bmesh
    names = opt["eye_meshes"]
    bones = opt["eye_bones"]
    require(len(names)==len(bones)==2 and len(set(names))==len(set(bones))==2, "Need two eyes")
    up = np.array(opt.get("up",[0,0,1]),float)
    left = np.array(opt.get("left",[1,0,0]),float)
    require(abs(np.linalg.norm(left)-1)<1e-4 and abs(np.linalg.norm(up)-1)<1e-4 and
            abs(left@up)<1e-4, "Choose perpendicular up and character-left unit vectors")
    forward = np.cross(left,up)
    expect = {"Up":up, "Down":-up, "Left":left, "Right":-left}
    out = {}
    lookup = {o.name:o for o in meshes}
    for i,(name,bone) in enumerate(zip(names,bones)):
        obj = lookup.get(name)
        require(obj and obj!=face and obj.find_armature()==rig, "Independent eye missing: "+name)
        b = rig.data.bones.get(bone)
        require(b and b.use_deform and b.parent, "Missing eye joint "+bone)
        ix = obj.vertex_groups[bone].index
        require(all(any(g.group==ix and g.weight>.999 for g in v.groups)
                    for v in obj.data.vertices), "Eye must be rigidly skinned to "+bone)
        bm=bmesh.new()
        try:
            bm.from_mesh(obj.data)
            require(all(e.is_manifold and e.is_contiguous for e in bm.edges)
                    and len(bm.verts)-len(bm.edges)+len(bm.faces)==2
                    and bm.calc_volume(signed=True)>0, "Open or inverted globe: "+name)
        finally:
            bm.free()
        pivot=np.array(rig.matrix_world@b.head_local)
        if not imported and opt.get("pivots"):
            locator=bpy.data.objects.get(opt["pivots"][i])
            require(locator and locator.type=="EMPTY" and locator.parent==rig
                    and locator.parent_type=="BONE" and locator.parent_bone==bone
                    and np.linalg.norm(np.asarray(locator.matrix_world.translation)-pivot)<1e-5,
                    "Expected a bone-parented empty at "+bone)
        mat=np.array(obj.matrix_world)
        keys=obj.data.shape_keys.key_blocks
        loc=xyz(keys[0])@mat[:3,:3].T+mat[:3,3]-pivot
        radii=np.linalg.norm(loc,axis=1)
        rad=float(radii.mean())
        require(rad>1e-6 and np.max(abs(radii-rad))<rad*.002, "Off-centre or non-spherical eye: "+name)
        front=loc@forward>.965*rad
        require(front.any(), "Insufficient front detail on "+name)
        travel={}
        for d,pair in PAIRS.items():
            k="eyeLook"+d+"Both"
            require(k in face.data.shape_keys.key_blocks and k in keys, "Missing shared gaze control "+k)
            single="eyeLook"+pair[i]
            delta=(xyz(keys[k])-xyz(keys[0]))@mat[:3,:3].T
            require(single in keys and np.max(abs(xyz(keys[k])-xyz(keys[single])))<1e-5,
                    "Incorrect single-eye pairing: "+single)
            travel[k]=float(np.mean(delta[front]@expect[d]))
            require(travel[k]>.012*rad and np.max(abs(np.linalg.norm(loc+delta,axis=1)-rad))<rad*.003,
                    "Stationary, inverted or distorted eye: "+k)
        out[name]={"bone":bone,"radius_world":rad,"rigid_vertices":len(loc),"travel_world":travel}
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mesh",default="Face")
    p.add_argument("--output",type=Path,help="Create missing paired controls in a NEW .blend")
    p.add_argument("--report",required=True,type=Path)
    p.add_argument("--eye-bones",nargs=2,metavar=("LEFT","RIGHT"))
    p.add_argument("--left",nargs=3,type=float,default=[1,0,0])
    p.add_argument("--up",nargs=3,type=float,default=[0,0,1])
    a = p.parse_args(sys.argv[sys.argv.index("--")+1:])
    require(bpy.app.background and bpy.data.filepath, "Use Blender -b file.blend")
    require(not a.report.exists() and a.report.suffix.lower()==".json", "Use a fresh .json report")
    if a.output:
        require(not a.output.exists() and a.output.suffix.lower()==".blend", "Choose an unused .blend path")
    obj = bpy.data.objects.get(a.mesh)
    require(obj and obj.type=="MESH" and not obj.library, "Choose an editable face mesh")
    data = audit_gaze(obj, a.output is not None, a.eye_bones, a.up, a.left)
    if a.output:
        audit_gaze(obj, False, a.eye_bones, a.up, a.left)
        a.output.parent.mkdir(parents=True,exist_ok=True)
        result = bpy.ops.wm.save_as_mainfile(filepath=str(a.output.resolve()), copy=True, compress=True)
        require("FINISHED" in result, "Could not save output")
    a.report.parent.mkdir(parents=True,exist_ok=True)
    with a.report.open("x",encoding="utf8") as f:
        json.dump({"mesh":a.mesh, "gaze":data, "tracking_overrides":MAPPING},f,indent=2)


if __name__=="__main__":
    main()
