"""Interpolate structured surface strips while pinning original control points. NumPy only."""
import numpy as np

def _axis(n,extra,closed=False):
    seg=n if closed else n-1
    if n<2 or (closed and n<3) or not isinstance(extra,int) or not 0<=extra<=seg:
        raise ValueError('Need 0..segment_count insertions per pass')
    t=np.arange(n,dtype=float)
    if extra:t=np.sort(np.r_[t,np.floor((np.arange(extra)+.5)*seg/extra)+.5])
    linear=np.zeros((len(t),n));cubic=linear.copy()
    for i,s in enumerate(t):
        k=int(s)
        if s==k:linear[i,k]=cubic[i,k]=1;continue
        linear[i,[k,(k+1)%n]]=.5
        if n<4 or (not closed and (k==0 or k==seg-1)):cubic[i]=linear[i]
        else:cubic[i,np.arange(k-1,k+3)%n]=np.array([-1,9,9,-1])/16
    return linear,cubic,np.flatnonzero(t==np.floor(t)),t/seg
def refine(xyz,shapes,weights,du,dv,*,closed_u=False,limit=0.0):
    """Inputs: [rows,cols,3] absolute positions and shape arrays, [rows,cols,bones] deform weights.
    For a tube, supply each vertex once. Return open seam per-corner UV coordinates and quad indices.
    The caller must handle caps, hard edges, shared patch boundaries, non-deform masks and materials.
    """
    xyz=np.asarray(xyz,float);weights=np.asarray(weights,float)
    h,w,d=xyz.shape
    if d!=3 or weights.ndim!=3 or weights.shape[:2]!=(h,w) or weights.shape[2]==0:raise ValueError('Invalid grid dimensions')
    if not np.isfinite(limit) or limit<0 or not np.isfinite(weights).all() or weights.min()<0 or weights.sum(2).min()<=0:raise ValueError('Check weights or deviation limit')
    lu,cu,iu,u=_axis(w,du,closed_u);lv,cv,iv,v=_axis(h,dv)
    def interp(a,U,V):
        return (V @ (U@a).reshape(h,-1)).reshape(len(V),len(U),-1)
    def insert(a):
        a=np.asarray(a,float)
        if a.shape!=xyz.shape or not np.isfinite(a).all():raise ValueError('Shape mismatch or nonfinite coordinates')
        base=interp(a,lu,lv)
        drift=interp(a,cu,cv)-base
        pos=base+drift*np.minimum(1,limit/np.maximum(1e-12,np.linalg.norm(drift,axis=2,keepdims=True)))
        if not np.array_equal(pos[np.ix_(iv,iu)],a):raise RuntimeError('Source vertex moved')
        return pos
    wg=interp(weights,lu,lv)
    if wg.shape[2]>4:
        remove=np.argsort(-wg,axis=2,kind='stable')[:,:,4:]
        np.put_along_axis(wg,remove,0.,axis=2)
    wg/=wg.sum(axis=2,keepdims=True)
    ids=np.arange(len(v)*len(u)).reshape(len(v),len(u))
    if closed_u:
        ids=np.c_[ids,ids[:,0]];u=np.r_[u,1.]
    def quads(m):return np.stack((m[:-1,:-1],m[:-1,1:],m[1:,1:],m[1:,:-1]),axis=2).reshape(-1,4)
    uv=np.stack(np.meshgrid(u,v),axis=2).reshape(-1,2)
    return dict(xyz=insert(xyz),shapes={k:insert(a) for k,a in shapes.items()},weights=wg,
                quads=quads(ids),loop_uv=uv[quads(np.arange(ids.size).reshape(ids.shape))],
                old_indices=np.arange(wg.shape[0]*wg.shape[1]).reshape(wg.shape[:2])[np.ix_(iv,iu)])
