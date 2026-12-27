"""Compare registered silhouettes, no auto-registration. NumPy and ImageMagick 7."""
import argparse,json,subprocess
from pathlib import Path
import numpy as np

def mask(path,mode):
    f=str(path.resolve())
    info=subprocess.check_output(['magick','identify','-format','%w %h %[channels]',f],text=True).split()
    w,h=map(int,info[:2])
    if mode=='alpha' and not info[2].lower().endswith('a'):raise ValueError('Need a transparent cutout or pass --*-mode white/black for a binary mask')
    op=['-alpha','extract'] if mode=='alpha' else ['-alpha','off','-colorspace','Gray']
    data=subprocess.check_output(['magick',f,*op,'-depth','8','gray:-'])
    a=np.frombuffer(data,np.uint8).reshape(h,w)>=128
    if mode=='black':a=~a
    if not a.any() or a.all():raise ValueError('Empty or full mask; check foreground and transparency')
    return a
def edge(a):
    z=np.pad(a,1)
    return a & ~(z[2:,1:-1]&z[:-2,1:-1]&z[1:-1,2:]&z[1:-1,:-2])
def dist(src,dst):
    # Exact Manhattan distance transform in two separable passes.
    q=np.where(dst,0,sum(src.shape)).astype(np.int32)
    for m in (q,q.T):
        i=np.arange(m.shape[1],dtype=np.int32)
        for v in (m,m[:,::-1]):
            v[:]=np.minimum.accumulate(v-i,axis=1)+i
    return q[src]
def score(a,b):
    if a.shape!=b.shape:raise ValueError('Use identical registered canvases')
    e,f=edge(a),edge(b)
    d=np.concatenate([dist(e,f),dist(f,e)])
    return dict(size_wh=list(a.shape[::-1]),iou_pct=round(100*int((a&b).sum())/int((a|b).sum()),5),
                missing_px=int((a&~b).sum()),extra_px=int((b&~a).sum()),
                edge_L1_mean_px=round(float(d.mean()),4),edge_L1_p95_px=float(np.percentile(d,95)),edge_L1_max_px=int(d.max()))
def main():
    p=argparse.ArgumentParser()
    for n in ['ref','model']:
        p.add_argument('--'+n,required=True,type=Path)
        p.add_argument('--'+n+'-mode',choices=['alpha','white','black'],default='alpha')
    p.add_argument('--report',required=True,type=Path)
    p.add_argument('--overlay',type=Path)
    a=p.parse_args()
    if a.report.exists() or (a.overlay and (a.overlay.exists() or a.overlay.suffix.lower()!='.png' or a.overlay.resolve()==a.report.resolve())):raise ValueError('Use fresh paths and PNG overlay')
    x,y=mask(a.ref,a.ref_mode),mask(a.model,a.model_mode)
    r=score(x,y);r.update(reference=a.ref.name,model=a.model.name,ref_mode=a.ref_mode,model_mode=a.model_mode)
    if a.overlay:
        img=np.array([[248,249,252],[222,83,44],[0,157,192],[44,48,65]],np.uint8)[x.astype(np.uint8)+2*y.astype(np.uint8)]
        h,w=x.shape
        subprocess.run(['magick','-size',str(w)+'x'+str(h),'-depth','8','rgb:-',str(a.overlay.resolve())],input=img.tobytes(),check=True)
    a.report.write_text(json.dumps(r,indent=2,ensure_ascii=False),encoding='utf8')
    print(json.dumps(r,ensure_ascii=False))
if __name__=='__main__':main()
