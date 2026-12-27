"""Read-only structural checks and evaluated contact tracking. No scene saves."""
import bpy
import json
import math
from mathutils import Vector


def audit(objects=None, budget=4, epsilon=.001):
    """Inspect scene meshes. Report raw group weights only on one active armature."""
    if budget<1 or epsilon<=0:
        raise ValueError("Invalid budget or epsilon")
    items=[]
    for o in bpy.context.scene.objects if objects is None else objects:
        if o.type!="MESH":
            continue
        keys=o.data.shape_keys
        allkeys=[k.name for k in keys.key_blocks] if keys else []
        missing=[]
        for k in allkeys:
            for a,b in [("Left","Right"),("Right","Left"),(".L",".R"),(".R",".L")]:
                if k.endswith(a) and k[:-len(a)]+b not in allkeys:
                    missing.append(k[:-len(a)]+b)
        mods=[m for m in o.modifiers if m.type=="ARMATURE" and m.show_viewport]
        rec=dict(mesh=o.name,vertices=len(o.data.vertices),scale=list(o.scale),
                 reflected=o.matrix_world.to_3x3().determinant()<0,shapes=allkeys,
                 unpaired=missing,modifiers=[m.name for m in mods],
                 parent_bone=o.parent_bone if o.parent_type=="BONE" else None)
        items.append(rec)
        if len(mods)!=1 or not mods[0].object or not mods[0].use_vertex_groups:
            rec["weights"]="skip: need one active armature with vertex groups"
            continue
        m=mods[0]
        rig=m.object
        deform={b.name for b in rig.data.bones if b.use_deform}
        groups={g.index for g in o.vertex_groups if g.name in deform}
        misses={k:dict(count=0,sample=[]) for k in ["unweighted","over_budget","not_normalized"]}
        rec.update(armature=rig.name,deform_bones=len(deform),weights=misses,
                   envelope=m.use_bone_envelopes,modifier_mask=m.vertex_group)
        for v in o.data.vertices:
            w=[x.weight for x in v.groups if x.group in groups and x.weight>1e-7]
            for cond,key in [(not w,"unweighted"),(len(w)>budget,"over_budget"),
                             (bool(w) and abs(sum(w)-1)>epsilon,"not_normalized")]:
                if cond:
                    bad=misses[key]
                    bad["count"]+=1
                    if len(bad["sample"])<12:
                        bad["sample"].append(v.index)
    return items


def contact(rig,bone,first,last,offset=(0,0,0),reference=None):
    """Measure displacement of a bone-local point from first contact, in Blender units.
    Supply an optional moving support object with a rigid world transform."""
    if rig.type!="ARMATURE" or bone not in rig.pose.bones or first>=last:
        raise ValueError("Need a pose bone and inclusive contact interval")
    sc=bpy.context.scene
    old=(sc.frame_current,sc.frame_subframe)
    local=Vector(offset)
    if len(local)!=3 or not all(math.isfinite(v) for v in local):
        raise ValueError("Invalid bone-local point")
    points=[]
    try:
        for i in range(first,last+1):
            sc.frame_set(i)
            graph=bpy.context.evaluated_depsgraph_get()
            ev=rig.evaluated_get(graph)
            p=ev.matrix_world @ ev.pose.bones[bone].matrix @ local
            if reference is not None:
                mat=reference.evaluated_get(graph).matrix_world
                basis=mat.to_3x3()
                delta=basis.transposed() @ basis
                if max(abs(delta[i][j]-float(i==j)) for i in range(3) for j in range(3))>1e-4:
                    raise ValueError("Use an unscaled rigid support frame")
                p=mat.inverted() @ p
            points.append(p)
    finally:
        sc.frame_set(old[0],subframe=old[1])
    ds=[p-points[0] for p in points]
    planar=[math.hypot(v.x,v.y) for v in ds]
    return dict(bone=bone,first=first,last=last,peak_xy=max(planar),
                worst_frame=first+planar.index(max(planar)),peak_z=max(abs(v.z) for v in ds),
                travel_xy=sum(math.hypot(v.x-w.x,v.y-w.y) for v,w in zip(ds,ds[1:])),
                basis=reference.name if reference is not None else "world",units="BU")


if __name__=="__main__":
    print(json.dumps(audit(),ensure_ascii=False,indent=2))
