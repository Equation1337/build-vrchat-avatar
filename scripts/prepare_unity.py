"""Create a desktop Unity import kit from a matching Blender round-trip receipt. No Unity launch."""
import argparse, hashlib, io, json, math, re, struct, tarfile, uuid, zipfile
from pathlib import Path
ASSETS=Path(__file__).resolve().parent.parent/'assets'
def read(p):return json.loads(p.read_text('utf-8-sig'))
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def check(ok,msg):
    if not ok:raise ValueError(msg)
def quoted(s):
    check(isinstance(s,str) and not any(ord(c)<32 for c in s),'Invalid profile string')
    return json.dumps(s,ensure_ascii=True)
def num(n):
    check(type(n) in (float,int) and math.isfinite(n) and abs(n)<1e5,'Invalid scalar')
    return format(n,'.9g')+'f'
def vector(v):
    check(len(v)==3,'Need xyz')
    return 'new Vector3('+','.join(map(num,v))+')'
def pairs(d):return ',\n            '.join('{'+quoted(k)+', '+quoted(v)+'}' for k,v in d.items())
def strings(L):return ', '.join(map(quoted,L))
def standing(p,report):
    if p.get('stand_from_pose'):
        check('blender_replay' in report,'Missing Blender pose replay')
        names=[p['bones'][s+b] for s in ('Left','Right') for b in ('UpperArm','LowerArm','Hand')]
        rot=report['stand_rotations']
        check(set(names)==set(rot) and all(len(q)==4 and abs(sum(x*x for x in q)-1)<1e-5 for q in rot.values()),'Check pose rotations')
        quats=',\n                '.join('new Quaternion('+', '.join(map(num,rot[n]))+')' for n in names)
        return '''var rig = root.GetComponentsInChildren<Transform>(true).ToDictionary(t=>t.name);
            var chain = new[] { '''+strings(names)+''' }.Select(n=>rig[n]).ToArray();
            var rest = chain.Select(b=>b.rotation).ToArray();
            var delta = new[] {
                '''+quats+'''
            };
            var basis = root.transform.rotation;
            for (int i=0;i<chain.Length;i++)
                chain[i].rotation = basis * delta[i] * Quaternion.Inverse(basis) * rest[i];'''
    if not p.get('stand_left'):
        return 'Debug.LogWarning("No calibrated stand vectors. Retained the import pose.");'
    v=p['stand_left']
    check(len(v)==3 and all(sum(z*z for z in t)>0 for t in v),'Need 3 nonzero stand directions')
    for side in ['Left','Right']:
        check(side+'MiddleProximal' in p['bones'],'Use a middle finger joint to calibrate hand direction or omit stand_left')
    return '''var bones=root.GetComponentsInChildren<Transform>(true).ToDictionary(t=>t.name);
            var targets=new Vector3[]{'''+','.join(map(vector,v))+'''};
            foreach (string side in new[]{"Left","Right"})
            {
                var chain=new[]{"UpperArm","LowerArm","Hand","MiddleProximal"}
                    .Select(k=>bones[Links[side+k]]).ToArray();
                for(int i=0;i<3;i++)
                {
                    var target=targets[i];
                    if(side=="Right")target.x=-target.x;
                    var dir=chain[i+1].position-chain[i].position;
                    if(dir.sqrMagnitude<1e-10f)throw new InvalidOperationException("Check arm lengths.");
                    chain[i].rotation=Quaternion.FromToRotation(dir,root.transform.TransformDirection(target))*chain[i].rotation;
                }
            }'''
def render(t,vals):
    src=(ASSETS/t).read_text('utf8')
    return re.sub(r'__([A-Z]+)__',lambda m:vals[m.group(1)],src)
def prepare(a):
    p=read(a.profile);r=read(a.report)
    check(r.get('pass') and not r['errors'] and 'roundtrip' in r,'Need a passing --export report')
    for k,f in [('profile',a.profile),('atlas',a.atlas),('fbx',a.fbx)]:
        check(r.get(k+'_sha256')==digest(f),'Stale or mismatched '+k+'; re-run avatar_check --export')
    ident=p['id']
    check(re.fullmatch('[A-Za-z][A-Za-z0-9_]{1,47}',ident) and not re.fullmatch('(?i:con|aux|prn|nul|com[0-9]|lpt[0-9])',ident),'Invalid unique asset ID')
    size=p['atlas_size'];pad=p['padding']
    check(size in (512,1024,2048,4096,8192) and type(pad)==int and 2<=pad<=size//8,'Check texture size and gutter')
    raw=a.atlas.read_bytes()
    check(raw[:8]==b'\x89PNG\r\n\x1a\n' and struct.unpack('>II',raw[16:24])==(size,size),'Need matching square PNG')
    check(p.get('single_atlas') and p.get('ink_group'),'Kit needs one atlas and a dedicated outline group')
    check(all('Ink' in m['colors'] for m in r['roundtrip']['meshes'].values()),'FBX outline data missing')
    layered=getattr(a,'layered_ink',False)
    if layered:
        errors=r.get('ink_corner_error',{})
        check(set(errors)==set(r['roundtrip']['meshes']) and errors and
              all(type(e) in (float,int) and 0<=e<=1e-5 for e in errors.values()),
              'Layered shading needs linear Ink verified by avatar_check --preserve-ink')
    check(len(p['visemes'])==15 and len(set(p['visemes']))==15,'Expected 15 different visemes in SDK order')
    bones=p['bones'];track=p['face_tracking'];over=p.get('tracking_overrides',{})
    required=['Hips','Spine','Chest','Neck','Head']+[s+k for s in ('Left','Right') for k in ('UpperArm','LowerArm','Hand','UpperLeg','LowerLeg','Foot')]
    check(set(required)<=bones.keys() and len(set(bones.values()))==len(bones),'Incomplete or repeated humanoid mapping')
    check(type(track)==bool and (track or not over),'Check tracking options')
    check(p['head_y']>0,'head_y is the head joint height in metres')
    need=set(p.get('required_shapes',[])) | {v for v in over.values() if v}
    if p.get('arkit52'):need.update(read(ASSETS/'face52.json'))
    check(need<=r['roundtrip']['meshes'][p['face_mesh']]['shape_motion_max_local'].keys(),'Unknown expression target')
    v=dict(ID=ident,SIZE=str(size),FOOTPRINT=format(pad*(.65625 if layered else .875),'.6f'),HEAD=num(p['head_y']),VIEW=vector(p['view']),
           STAND=standing(p,r),BONES=pairs(bones),FACE=quoted(p['face_mesh']),OVERRIDES=pairs(over),
           REQUIRED=strings(sorted(need)),PHONES=strings(p['visemes']))
    gaze=p.get('linked_gaze')
    v['GAZE']=''
    if gaze:
        check(track and r['roundtrip'].get('linked_gaze'),'Missing paired eye audit or native tracking')
        meshes=gaze.get('eye_meshes',[])
        if meshes:
            bones=gaze['eye_bones']
            check(len(meshes)==2 and len(bones)==2 and set(meshes)==set(r['roundtrip']['linked_gaze']),
                  'Expected two independently verified eyeballs')
            check(bones==[p['bones'][k] for k in ('LeftEye','RightEye')],'Eye order or bone mapping mismatch')
            v['GAZE']=render('Gaze.cs.in',dict(MESHES=strings(meshes),BONES=strings(bones)))
    script=render('Avatar.cs.in',v)
    if not track:
        script=script[:script.index('            // BEGIN TRACKING')]+'''            d.lipSync=VRC_AvatarDescriptor.LipSyncStyle.VisemeBlendShape;
            d.VisemeSkinnedMesh=face;
            d.VisemeBlendShapes=phones;
'''+script[script.index('            EditorUtility.SetDirty(d);'):]
        script=script[:script.index('        private static readonly Dictionary<string,string> Overrides')]+script[script.index('        private static void Configure('):]
    base='Assets/'+ident
    data={base:None,base+'/Editor':None,base+'/Editor/BuildAvatar.cs':script.encode(),
          base+'/'+ident+'.fbx':a.fbx.read_bytes(),base+'/'+ident+'.png':raw,
          base+'/'+ident+'Cel.shader':render('LayeredCel.shader.in' if layered else 'Cel.shader.in',v).encode()}
    if gaze:
        data[base+'/Editor/GazePreview.cs']=render('GazePreview.cs.in',dict(
            ID=ident,TARGETS=strings([p['face_mesh']]+gaze.get('eye_meshes',[])))).encode()
    importers=read(ASSETS/'importers.json')
    records={}
    out=a.out
    out.mkdir(parents=True,exist_ok=False)
    for path,content in data.items():
        uid=uuid.uuid5(uuid.NAMESPACE_URL,'vrchat-avatar-kit/v1/'+path).hex
        importer=importers[Path(path).suffix or 'folder'].replace('__GUID__',uid).replace('__SIZE__',str(size)).encode()
        records[uid+'/pathname']=path.encode()
        records[uid+'/asset.meta']=importer
        (out/path).parent.mkdir(parents=True,exist_ok=True)
        (out/(path+'.meta')).write_bytes(importer)
        if content is not None:
            records[uid+'/asset']=content
            (out/path).write_bytes(content)
        else:(out/path).mkdir()
    target=out/(ident+'.unitypackage')
    with tarfile.open(target,'w:gz') as tar:
        for k,blob in records.items():
            info=tarfile.TarInfo(k);info.size=len(blob);tar.addfile(info,io.BytesIO(blob))
    with tarfile.open(target,'r:gz') as tar:
        check(set(tar.getnames())==records.keys(),'Wrong asset set')
        for k,blob in records.items():check(tar.extractfile(k).read()==blob,'Invalid '+k)
    fallback=out/(ident+'-Assets.zip')
    with zipfile.ZipFile(fallback,'x',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        for path in sorted((out/'Assets').rglob('*')):
            if path.is_file():z.write(path,path.relative_to(out).as_posix())
    with zipfile.ZipFile(fallback) as z:
        actual={name:z.read(name) for name in z.namelist()}
        expected={}
        for key,val in records.items():
            if key.endswith('/pathname'):
                prefix=key[:-8];path=val.decode()
                expected[path+'.meta']=records[prefix+'asset.meta']
                if prefix+'asset' in records:expected[path]=records[prefix+'asset']
        check(expected==actual and z.testzip() is None,'Fallback ZIP mismatch')
    print('Assets fallback:',fallback,'SHA256',digest(fallback))
    print('Archive verified:',target,'SHA256',digest(target))
    print('In a clean VRChat PC avatar project run Tools/'+ident+'/Build PC Avatar; inspect and Build & Test.')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    for n in ('profile','report','fbx','atlas','out'):ap.add_argument('--'+n,required=True,type=Path)
    ap.add_argument('--layered-ink',action='store_true',help='Use authored RGB masks with the eight-sample opaque desktop shader')
    prepare(ap.parse_args())
