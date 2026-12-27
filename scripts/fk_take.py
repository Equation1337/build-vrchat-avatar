"""Blender 5.2. Sample an evaluated source into a clean FK rest rig in shared world axes."""
import math
import bpy
from mathutils import Matrix


def rotation(m):
    b=m.to_3x3()
    test=b.transposed() @ b
    if (b.determinant()<0 or max(abs(test[i][j]-float(i==j))
                                  for i in range(3) for j in range(3))>1e-4):
        raise ValueError("Apply or remove scale, stretch, reflection and shear on copies first")
    return b.to_quaternion().normalized()


def retarget(source,target,mapping,first,last,root=None,stride=1.):
    """mapping is {target_bone: source_bone}. root is optional target top bone.
    Both armatures must share a rest stance, facing and static object transforms.
    Bake mapped rotations, and root displacement relative to the rest head if requested.
    All target ancestors must be mapped. Use a clean quaternion FK rig. No IK solve."""
    if source==target or any(a.type!="ARMATURE" for a in (source,target)):
        raise ValueError("Need two distinct armatures")
    if not mapping or first>last or not math.isfinite(stride) or stride<=0:
        raise ValueError("Invalid mapping, range or root scale")
    if not target.is_editable or target.parent or target.constraints:
        raise ValueError("Need an editable unparented target with no object constraints")
    ad=target.animation_data
    if ad and (ad.action or ad.drivers or ad.nla_tracks):
        raise ValueError("Target must be free of animation and drivers")
    if len(set(mapping.values()))!=len(mapping):
        raise ValueError("Use one-to-one FK pairs")
    if root is not None and (root not in mapping or target.data.bones[root].parent):
        raise ValueError("Root must be a mapped top bone")
    order=sorted(mapping,key=lambda k:len(target.data.bones[k].parent_recursive))
    scene=bpy.context.scene
    old=(scene.frame_current,scene.frame_subframe)
    T=target.matrix_world.copy()
    S=source.matrix_world.copy()
    tq=rotation(T)
    rotation(S)
    corrections={}
    backup={}
    for name in order:
        pb=target.pose.bones[name]
        if pb.parent and pb.parent.name not in mapping:
            raise ValueError("Map all ancestors of "+name)
        m=pb.matrix_basis
        if (pb.constraints or pb.rotation_mode!="QUATERNION" or not pb.bone.use_inherit_rotation
                or max(abs(m[i][j]-float(i==j)) for i in range(4) for j in range(4))>1e-5):
            raise ValueError("Need rest, unconstrained, quaternion FK target: "+name)
        backup[name]=(pb.rotation_quaternion.copy(),pb.location.copy())
        sq0=rotation(S @ source.data.bones[mapping[name]].matrix_local)
        tq0=rotation(T @ pb.bone.matrix_local)
        corrections[name]=sq0.inverted() @ tq0
    prev={}
    writing=False
    try:
        for f in range(first,last+1):
            scene.frame_set(f)
            ev=source.evaluated_get(bpy.context.evaluated_depsgraph_get())
            if max(abs(ev.matrix_world[i][j]-S[i][j]) for i in range(4) for j in range(4))>1e-5:
                raise ValueError("Bake source object motion into its root bone first")
            desired={}
            for name in order:
                pb=target.pose.bones[name]
                sp=ev.pose.bones[mapping[name]]
                q=tq.inverted() @ rotation(S @ sp.matrix) @ corrections[name]
                desired[name]=q
                bind=rotation(pb.bone.matrix_local)
                if pb.parent:
                    bind=rotation(pb.parent.bone.matrix_local).inverted() @ bind
                    q=desired[pb.parent.name].inverted() @ q
                local=(bind.inverted() @ q).normalized()
                if name in prev and prev[name].dot(local)<0:
                    local.negate()
                prev[name]=local.copy()
                writing=True
                pb.rotation_quaternion=local
                if not pb.keyframe_insert(data_path="rotation_quaternion",frame=f,group=name):
                    raise RuntimeError("Failed to bake "+name)
                if name==root:
                    d=S.to_3x3() @ (sp.matrix.translation-sp.bone.matrix_local.translation)
                    pb.location=bind.inverted() @ (tq.inverted() @ d)*stride
                    if not pb.keyframe_insert(data_path="location",frame=f,group=name):
                        raise RuntimeError("Failed to bake root translation")
        act=target.animation_data.action
        act.name=target.name+".FKTake"
        for layer in act.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for point in curve.keyframe_points:
                            point.interpolation="LINEAR"
                        curve.update()
        return dict(action=act.name,pairs=len(order),frames=last-first+1,root=root)
    except Exception:
        if writing:
            if target.animation_data:
                failed=target.animation_data.action
                if ad is None:
                    target.animation_data_clear()
                else:
                    target.animation_data.action=None
                if failed and failed.users==0:
                    bpy.data.actions.remove(failed)
            for name,(q,p) in backup.items():
                target.pose.bones[name].rotation_quaternion=q
                target.pose.bones[name].location=p
        raise
    finally:
        scene.frame_set(old[0],subframe=old[1])
