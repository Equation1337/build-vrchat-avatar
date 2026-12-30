"""Blender background process only. Inspect or FBX round-trip a working copy."""
import argparse, hashlib, json, runpy, sys
from pathlib import Path
import bpy
import numpy as np
from mathutils import Matrix, Quaternion
HERE=Path(__file__).resolve().parent
audit=runpy.run_path(str(HERE/'rig_audit.py'))['audit']
def args():
 p=argparse.ArgumentParser()
 p.add_argument('--report',required=True,type=Path)
 g=p.add_mutually_exclusive_group()
 g.add_argument('--fbx',type=Path)
 g.add_argument('--export',type=Path)
 p.add_argument('--profile',type=Path)
 p.add_argument('--budget',type=int)
 p.add_argument('--rig')
 p.add_argument('--mesh',action='append')
 p.add_argument('--atlas',type=Path)
 p.add_argument('--packed',action='store_true')
 p.add_argument('--preserve-ink',action='store_true',help='Keep an authored linear POINT FLOAT_COLOR Ink layer and compare every corner on export.')
 p.add_argument('--aa-copy',type=Path)
 p.add_argument('--samples',type=int,default=64)
 p.add_argument('--width',type=int,default=4096)
 return p.parse_args(sys.argv[sys.argv.index('--')+1:])
def sha(data):return hashlib.sha256(data).hexdigest()
def fresh(p):
 if p.exists():raise ValueError('Choose an unused output path: '+str(p))
 p.parent.mkdir(parents=True,exist_ok=True)
def load_fbx(f,linear=False):
 bpy.ops.wm.read_factory_settings(use_empty=True)
 bpy.ops.import_scene.fbx(filepath=str(f.resolve()),colors_type="LINEAR" if linear else "SRGB",use_anim=False,ignore_leaf_bones=False)
def choose(a,imported):
 objs=list(bpy.context.scene.objects)
 rigs=[o for o in objs if o.type=='ARMATURE' and (imported or not a.rig or o.name==a.rig)]
 if len(rigs)!=1:raise ValueError('Need one rig. Use --rig NAME. Found '+str([r.name for r in rigs]))
 meshes=[o for o in objs if o.type=='MESH' and (imported or not a.mesh or o.name in a.mesh)]
 if not meshes or (not imported and a.mesh and set(a.mesh)!=set(o.name for o in meshes)):raise ValueError('Mesh selection missing')
 return rigs[0],meshes
def coords(seq):
 arr=np.empty(3*len(seq),dtype=np.float32);seq.foreach_get('co',arr)
 return arr.reshape(-1,3)
def linear_ink(o, imported=False):
 d=o.data
 if list(d.color_attributes.keys())!=['Ink']:
  raise ValueError(o.name+' expected just one Ink color layer, preserve other layers with a custom profile')
 c=d.color_attributes['Ink']
 if not imported and (c.domain!='POINT' or c.data_type!='FLOAT_COLOR'):
  raise ValueError(o.name+' need POINT FLOAT_COLOR Ink on source')
 if c.domain not in ('POINT','CORNER') or not len(c.data):
  raise ValueError(o.name+' unsupported or empty Ink')
 values=np.empty(len(c.data)*4,'f')
 c.data.foreach_get('color',values)
 if not np.isfinite(values).all() or values.min() < -1e-6 or values.max() > 1.000001:
  raise ValueError(o.name+' invalid linear Ink range')
 rgba=values.reshape(-1,4)
 if c.domain=='POINT':
  indices=np.empty(len(d.loops),'i')
  d.loops.foreach_get('vertex_index',indices)
  rgba=rgba[indices]
 if not len(rgba):raise ValueError(o.name+' Ink has no face corners')
 return rgba
def examine(a,prof,imported,errs):
 rig,meshes=choose(a,imported)
 parents={b.name:(b.parent.name if b.parent else None) for b in rig.data.bones}
 weights=audit(meshes,budget=4)
 report={'bones':parents,'meshes':{},'triangles':0,'warnings':[],'images':{}}
 tag='FBX' if imported else 'source'
 def fail(msg):errs.append(tag+': '+msg)
 for k,b in prof.get('bones',{}).items():
  if b not in parents:fail('missing '+k+' -> '+b)
 allshapes=set()
 for o,r in zip(meshes,weights):
  d=o.data;v=coords(d.vertices);n=o.name
  d.calc_loop_triangles();tri=len(d.loop_triangles)
  if not len(v) or not tri or not np.isfinite(v).all():fail(n+' empty/nonfinite geometry')
  if not d.uv_layers.active:fail(n+' no active UV')
  else:
   uv=np.empty(len(d.loops)*2,'f');d.uv_layers.active.data.foreach_get('uv',uv)
   if not np.isfinite(uv).all():fail(n+' nonfinite UV')
   if len(uv) and (uv.min()<-.00001 or uv.max()>1.00001):report['warnings'].append(n+' UV extends beyond one tile')
  if r.get('armature')!=rig.name or not isinstance(r['weights'],dict):fail(n+' missing or ambiguous skin; exclude rigid props explicitly')
  elif any(q['count'] for q in r['weights'].values()):fail(n+' weights outside limits')
  if r['unpaired']:report['warnings'].append(n+' unpaired '+str(r['unpaired']))
  if r['reflected']:report['warnings'].append(n+' negative world transform')
  if not np.isfinite(np.array(o.matrix_world)).all():fail(n+' nonfinite world transform')
  shape={}
  if d.shape_keys:
   keys=d.shape_keys.key_blocks
   for key in list(keys)[1:]:
    delta=coords(key.data)-coords(key.relative_key.data if key.relative_key else keys[0].data)
    amp=float(np.linalg.norm(delta,axis=1).max(initial=0))
    if not np.isfinite(amp):fail(n+' nonfinite '+key.name);amp=None
    elif amp<1e-7:
     msg=n+' static '+key.name
     if key.name in prof.get('allow_static',['vrc.v_sil']):report['warnings'].append(msg)
     else:fail(msg)
    shape[key.name]=amp;allshapes.add(key.name)
  rec={'triangles':tri,'vertices':len(v),'shape_motion_max_local':shape,'skin':r,
       'modifiers':[m.name for m in o.modifiers],'colors':list(d.color_attributes.keys())}
  if a.preserve_ink:
   ink=linear_ink(o,imported)
   rec['ink_range']=[ink.min(0).tolist(),ink.max(0).tolist()]
  report['meshes'][n]=rec;report['triangles']+=tri
  if len(v) and np.isfinite(v).all() and np.isfinite(np.array(o.matrix_world)).all():
   mat=np.asarray(o.matrix_world)
   world=v@mat[:3,:3].T+mat[:3,3]
   rec['rest_bounds_world']=[world.min(axis=0).tolist(),world.max(axis=0).tolist()]
  for mat in d.materials:
   if mat and mat.node_tree:
    for node in mat.node_tree.nodes:
     if node.type=='TEX_IMAGE' and node.image:
      im=node.image
      report['images'][im.name]={'size':list(im.size),'packed_sha256':sha(im.packed_file.data) if im.packed_file else None}
  if imported and prof.get('ink_group') and not d.color_attributes:fail(n+' missing outline color attribute')
 controlled=allshapes
 if prof.get('face_mesh'):
  n=prof['face_mesh']
  if n not in report['meshes']:fail('cannot find face mesh '+n)
  controlled=set(report['meshes'].get(n,{}).get('shape_motion_max_local',{}))
 if 'linked_gaze' in prof:
  try:
   gaze=runpy.run_path(str(HERE/'linked_gaze.py'))
   opt=prof['linked_gaze']
   target=next(obj for obj in meshes if obj.name==prof['face_mesh'])
   if opt.get('eye_meshes'):
    report['linked_gaze']=gaze['audit_spheres'](meshes,rig,target,opt,imported)
   else:
    report['linked_gaze']=gaze['audit_gaze'](target,eye_bones=opt.get('eye_bones'),
      vertical=opt.get('up',[0,0,1]),left=opt.get('left',[1,0,0]))
   if prof.get('face_tracking') and any(prof.get('tracking_overrides',{}).get(k)!=v
       for k,v in gaze['MAPPING'].items()):fail('incomplete paired gaze mapping')
  except (KeyError, ValueError, StopIteration, TypeError, AttributeError) as e:
   fail('linked gaze: '+str(e))
 need=set(prof.get('visemes',[])) | set(prof.get('required_shapes',[]))
 if prof.get('arkit52'):need.update(json.loads((HERE.parent/'assets/face52.json').read_text('utf8')))
 if need-controlled:fail('missing facial channels '+str(sorted(need-controlled)))
 if not imported:
  if prof.get('single_atlas') and a.atlas:
   if len(report['images'])!=1:fail('expected one texture in the selected meshes')
   for obj in meshes:
    mat=obj.data.materials[0] if obj.data.materials else None
    if not mat or not mat.node_tree or not any(t.type=='TEX_IMAGE' and t.image and t.image.name in report['images'] for t in mat.node_tree.nodes):
     fail(obj.name+' slot 0 must contain the atlas')
  if a.packed and (not report['images'] or any(not im['packed_sha256'] for im in report['images'].values())):fail('unpacked or missing images')
  if a.atlas and sha(a.atlas.read_bytes()) not in [x['packed_sha256'] for x in report['images'].values()]:fail('atlas bytes do not match packed texture')
 if a.budget and report['triangles']>a.budget:fail('triangle budget exceeded')
 report['shape_count']=sum(len(q['shape_motion_max_local']) for q in report['meshes'].values())
 return report,rig,meshes
# Unity root-space axes for a Blender avatar facing -Y, with +Z up.
FRAME=Matrix(((-1,0,0),(0,0,1),(0,-1,0)))
def arm_pose(p,rig):
 if p.get('stand_left'):raise ValueError('Choose stand_from_pose OR stand_left')
 if rig.data.pose_position!='POSE':raise ValueError('Display your standing pose, not Rest Position')
 if rig.matrix_world.to_3x3().determinant()<=0:raise ValueError('Resolve reflected armature first')
 q=FRAME@rig.matrix_world.to_quaternion().to_matrix()
 result={}
 for side in ['Left','Right']:
  for part in ['UpperArm','LowerArm','Hand']:
   n=p['bones'][side+part]
   b=rig.pose.bones[n]
   rot=(q@b.matrix.to_3x3()@b.bone.matrix_local.to_3x3().inverted()@q.inverted()).to_quaternion().normalized()
   result[n]=[rot.x,rot.y,rot.z,rot.w]
 return result
def replay(pose,rig):
 q=FRAME@rig.matrix_world.to_quaternion().to_matrix()
 for n,(x,y,z,w) in pose.items():
  b=rig.pose.bones[n]
  rot=q.inverted()@Quaternion((w,x,y,z)).normalized().to_matrix()@q@b.bone.matrix_local.to_3x3()
  mat=rot.to_4x4();mat.translation=b.head
  b.matrix=mat
  bpy.context.view_layer.update()
def snapshot(rig,meshes):
 for o in meshes:
  for m in o.modifiers:
   if m.type!='ARMATURE':m.show_viewport=False
 bpy.context.view_layer.update()
 dep=bpy.context.evaluated_depsgraph_get()
 data={('joint',b.name):np.asarray(rig.matrix_world@b.head) for b in rig.pose.bones}
 for o in meshes:
  ev=o.evaluated_get(dep);mat=np.asarray(ev.matrix_world)
  data['skin',o.name]=coords(ev.data.vertices)@mat[:3,:3].T+mat[:3,3]
  d=o.data
  uv=np.empty(len(d.loops)*2,'f');d.uv_layers.active.data.foreach_get('uv',uv)
  data['uv',o.name]=uv.reshape(-1,2)
  if d.shape_keys:
   for k in list(d.shape_keys.key_blocks)[1:]:
    data['shape',o.name,k.name]=(coords(k.data)-coords(k.relative_key.data))@mat[:3,:3].T
 return data
def check_pose(x,y,errors):
 metrics={}
 for k,v in x.items():
  if k not in y or y[k].shape!=v.shape:errors.append('replay data differs: '+str(k));continue
  err=float(np.max(np.linalg.norm(y[k]-v,axis=-1)))
  if not np.isfinite(err):errors.append('nonfinite pose error '+str(k));continue
  label=k[0]+'_max_error'+('_m' if k[0]!='uv' else '')
  metrics[label]=max(metrics.get(label,0.),err)
  if err>(1e-5 if k[0]=='uv' else 1e-4):errors.append('replay mismatch '+str(k)+' '+str(err))
 return metrics
def export(a,p,rig,meshes):
 if a.export.suffix.lower()!='.fbx':raise ValueError('FBX path required')
 for o in meshes:
  for m in list(o.modifiers):
   if m.type!='ARMATURE':
    if m.name not in p.get('omit_modifiers',[]):raise ValueError('Resolve modifier before export: '+o.name+'/'+m.name)
    o.modifiers.remove(m)
  if o.data.shape_keys:
   for k in o.data.shape_keys.key_blocks[1:]:
    if abs(k.value)>1e-6:raise ValueError('Set neutral shape weights first: '+k.name)
  g=p.get('ink_group')
  if g:
   if g not in o.vertex_groups:raise ValueError('missing outline mask '+g)
   if g in rig.data.bones:raise ValueError('outline mask would remove a bone group '+g)
   group=o.vertex_groups[g]
   if a.preserve_ink:
    o.data.color_attributes.active_color=o.data.color_attributes['Ink']
   else:
    if o.data.color_attributes:raise ValueError('preserve existing color layers; use --preserve-ink for authored Ink or adapt export explicitly')
    vals=[]
    for v in o.data.vertices:
     s=next((a.weight for a in v.groups if a.group==group.index),0.0);vals.extend([s,s,s,1.])
    c=o.data.color_attributes.new(name='Ink',domain='POINT',type='BYTE_COLOR')
    c.data.foreach_set('color',vals);o.data.color_attributes.active_color=c
   o.vertex_groups.remove(group)
  if p.get('single_atlas'):
   if any(poly.material_index for poly in o.data.polygons):raise ValueError('multiple active materials on '+o.name)
   while len(o.data.materials)>1:o.data.materials.pop(index=len(o.data.materials)-1)
 if rig.constraints or any(b.constraints for b in rig.pose.bones) or rig.animation_data and (rig.animation_data.action or rig.animation_data.nla_tracks or rig.animation_data.drivers):
  raise ValueError('Provide a clean deform rig without live constraints/actions')
 for b in rig.pose.bones:b.matrix_basis=Matrix.Identity(4)
 bpy.context.view_layer.update();bpy.ops.object.select_all(action='DESELECT')
 markers=[]
 for name in p.get('linked_gaze',{}).get('pivots',[]):
  obj=bpy.data.objects.get(name)
  if not obj or obj.type!='EMPTY' or obj.parent!=rig:raise ValueError('Missing locator '+name)
  markers.append(obj)
 for o in [rig,*meshes,*markers]:o.select_set(True)
 bpy.context.view_layer.objects.active=rig
 bpy.ops.export_scene.fbx(filepath=str(a.export.resolve()),use_selection=True,object_types={'ARMATURE','MESH','EMPTY'},
  apply_unit_scale=True,apply_scale_options='FBX_SCALE_UNITS',use_space_transform=True,bake_space_transform=False,
  use_mesh_modifiers=False,mesh_smooth_type='OFF',colors_type='LINEAR',use_armature_deform_only=False,
  add_leaf_bones=False,primary_bone_axis='Y',secondary_bone_axis='X',armature_nodetype='NULL',
  bake_anim=False,path_mode='STRIP',axis_forward='-Z',axis_up='Y')
def compare(a,b,errs):
 for k in ('triangles','bones','shape_count'):
  if a[k]!=b[k]:errs.append('roundtrip '+k+' changed')
 if a['meshes'].keys()!=b['meshes'].keys():errs.append('mesh names changed')
 for n,m in a['meshes'].items():
  if n not in b['meshes']:continue
  q=b['meshes'][n]
  for k in ('vertices','triangles'):
   if m[k]!=q[k]:errs.append(n+' '+k+' changed')
  if 'rest_bounds_world' in m and 'rest_bounds_world' in q:
   if not np.allclose(m['rest_bounds_world'],q['rest_bounds_world'],atol=.0001,rtol=.0001):errs.append(n+' world bounds changed; check axes and units')
  if m['shape_motion_max_local'].keys()!=q['shape_motion_max_local'].keys():errs.append(n+' shape names changed')
def main():
 if not bpy.app.background:raise RuntimeError('Run in a new Blender background process')
 a=args();prof=json.loads(a.profile.read_text('utf-8-sig')) if a.profile else {}
 if a.fbx and (a.atlas or a.packed or a.aa_copy):raise ValueError('Packed texture and render settings require a blend source')
 for f in [a.report,a.export,a.aa_copy]:
  if f:fresh(f)
 if len({str(f.resolve()).casefold() for f in (a.report,a.export,a.aa_copy) if f})!=sum(bool(f) for f in (a.report,a.export,a.aa_copy)):raise ValueError('Output paths must differ')
 if a.budget is not None and a.budget<1:raise ValueError('Choose a positive --budget')
 if a.report.suffix.lower()!='.json':raise ValueError('Use a .json report')
 errs=[];out={'errors':errs,'version':bpy.app.version_string,'profile_sha256':sha(a.profile.read_bytes()) if a.profile else None,'atlas_sha256':sha(a.atlas.read_bytes()) if a.atlas else None}
 try:
  if a.fbx:load_fbx(a.fbx,a.preserve_ink)
  src,rig,meshes=examine(a,prof,bool(a.fbx),errs)
  out['input']=src
  if a.aa_copy and not errs:
   if a.aa_copy.suffix.lower()!='.blend' or min(a.width,a.samples)<1:raise ValueError('invalid render copy')
   s=bpy.context.scene
   if s.render.engine!='CYCLES':raise ValueError('Specific preset is for Cycles only; keep the material engine')
   s.cycles.samples=a.samples;s.cycles.use_denoising=False;s.cycles.use_adaptive_sampling=False
   s.cycles.pixel_filter_type='BLACKMAN_HARRIS';s.render.filter_size=1.32
   s.render.resolution_y=round(a.width*s.render.resolution_y/s.render.resolution_x)
   s.render.resolution_x=a.width;s.render.resolution_percentage=100
   bpy.ops.wm.save_as_mainfile(filepath=str(a.aa_copy.resolve()),copy=True,compress=True)
  if a.export and not errs:
   if prof.get('stand_from_pose'):
    if abs(bpy.context.scene.unit_settings.scale_length-1)>1e-6:raise ValueError('Pose replay expects metre units')
    out['stand_rotations']=arm_pose(prof,rig)
    out['pose_frame']=bpy.context.scene.frame_current
    original=snapshot(rig,meshes)
   if a.preserve_ink:colors={o.name:linear_ink(o) for o in meshes}
   export(a,prof,rig,meshes);load_fbx(a.export,a.preserve_ink)
   out['roundtrip'],rig2,meshes2=examine(a,prof,True,errs)
   compare(src,out['roundtrip'],errs)
   if a.preserve_ink:
    out['ink_corner_error']={}
    for obj in meshes2:
     before=colors.get(obj.name)
     after=linear_ink(obj,True)
     if before is None or after.shape!=before.shape:
      errs.append(obj.name+' Ink corner layout changed')
      continue
     error=float(np.max(np.abs(before-after)))
     out['ink_corner_error'][obj.name]=error
     if error>1e-5:errs.append(obj.name+' Ink values or corner order changed: '+str(error))
   if 'stand_rotations' in out and not errs:
    replay(out['stand_rotations'],rig2)
    out['blender_replay']=check_pose(original,snapshot(rig2,meshes2),errs)
   out['fbx_sha256']=sha(a.export.read_bytes())
  elif a.fbx:out['fbx_sha256']=sha(a.fbx.read_bytes())
 except Exception as e:
  errs.append(str(e));raise
 finally:
  out['pass']=not errs
  a.report.write_text(json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
 if errs:raise ValueError(str(errs))
 print('PASS',src['triangles'],'triangles',len(src['bones']),'bones',src['shape_count'],'shapes')
if __name__=='__main__':main()
