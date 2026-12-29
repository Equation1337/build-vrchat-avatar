"""Offline Blender skin test. Does not configure or emulate VRChat components."""
import argparse,sys,json,math
import bpy
import numpy as np
from mathutils import Matrix
from pathlib import Path

def coords(meshes):
    bpy.context.view_layer.update()
    graph=bpy.context.evaluated_depsgraph_get()
    out={}
    for obj in meshes:
        ev=obj.evaluated_get(graph)
        pts=np.empty(len(ev.data.vertices)*3,'f')
        ev.data.vertices.foreach_get('co',pts)
        m=np.asarray(ev.matrix_world)
        out[obj.name]=pts.reshape(-1,3)@m[:3,:3].T+m[:3,3]
    return out

def run(rig,roots,angle,eps):
    if rig.type!='ARMATURE' or rig.data.pose_position!='POSE':raise ValueError('select a posed armature')
    meshes=[o for o in bpy.context.scene.objects if o.type=='MESH' and any(m.type=='ARMATURE' and m.object==rig for m in o.modifiers)]
    if not meshes:raise ValueError('No skinned meshes')
    chains={};owners={};report={};issues=[]
    for root in roots:
        b=rig.pose.bones[root];chain=[]
        while b:
            n=b.name
            if n in owners:raise ValueError('two solvers would drive '+n)
            if len(b.children)>1:raise ValueError('branch requires explicit split or ignore list: '+n)
            owners[n]=root;chain.append(n)
            if b.length<eps:issues.append(n+' zero length')
            b=b.children[0] if b.children else None
        chains[root]=chain
    base=coords(meshes)
    for n in owners:
        b=rig.pose.bones[n];saved=b.matrix_basis.copy()
        selected=[o for o in meshes if o.vertex_groups.get(n)]
        travel={}
        try:
            b.matrix_basis=saved@Matrix.Rotation(math.radians(angle),4,'X')
            for name,xyz in coords(selected).items():
                d=np.linalg.norm(xyz-base[name],axis=1)
                if not np.isfinite(d).all():raise ValueError('Nonfinite motion '+name)
                travel[name]=dict(peak=float(d.max(initial=0)),moved=int(np.count_nonzero(d>eps)))
        finally:
            b.matrix_basis=saved
            bpy.context.view_layer.update()
        report[n]=travel
        if not any(q['moved'] for q in travel.values()):issues.append(n+' no visible response on a matching mesh')
    drift=max(float(np.max(np.abs(base[n]-x),initial=0)) for n,x in coords(meshes).items())
    if drift>eps:issues.append('rest drift')
    return dict(roots=chains,bone_count=len(owners),displacements=report,reset_error=drift,issues=issues)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--rig',required=True);p.add_argument('--root',action='append',required=True)
    p.add_argument('--degrees',type=float,default=10);p.add_argument('--eps',type=float,default=1e-5)
    p.add_argument('--out',type=Path)
    a=p.parse_args(sys.argv[sys.argv.index('--')+1:])
    result=run(bpy.data.objects[a.rig],a.root,a.degrees,a.eps)
    if a.out:
        with a.out.open('x',encoding='utf8') as f:json.dump(result,f,indent=2)
    print('Chains',len(result['roots']),'Bones',result['bone_count'],'Reset error',result['reset_error'])
    if result['issues']:raise ValueError(result['issues'])