"""Lay out already sized UV boxes without rotation. Origin bottom-left. Does not edit a blend."""
import argparse,json
from pathlib import Path
def plan(islands,size=8192,pad=32):
    if not islands or type(size)!=int or size<=0 or type(pad)!=int or pad<1:raise ValueError('Empty plan or invalid dimensions')
    for name,dim in islands.items():
        if not name or len(dim)!=2 or any(type(n)!=int or n<1 for n in dim):raise ValueError('Invalid island '+name)
    free=[(0,0,size,size)]
    slots={};pixels=0
    for name,(w,h) in sorted(islands.items(),key=lambda e:-max(e[1])):
        W,H=w+2*pad,h+2*pad
        fits=[(min(c-W,d-H),max(c-W,d-H),x,y) for x,y,c,d in free if c>=W and d>=H]
        if not fits:raise ValueError('No fit for '+name+'; reduce lower-priority allocations or try another layout')
        _,_,u,v=min(fits);nxt=set()
        for x,y,c,d in free:
            if u+W<=x or v+H<=y or u>=x+c or v>=y+d:nxt.add((x,y,c,d));continue
            if x<u:nxt.add((x,y,u-x,d))
            if x+c>u+W:nxt.add((u+W,y,x+c-u-W,d))
            if y<v:nxt.add((x,y,c,v-y))
            if y+d>v+H:nxt.add((x,v+H,c,y+d-v-H))
        free=[f for f in nxt if not any(f!=g and f[0]>=g[0] and f[1]>=g[1] and f[0]+f[2]<=g[0]+g[2] and f[1]+f[3]<=g[1]+g[3] for g in nxt)]
        x,y=u+pad,v+pad
        slots[name]=dict(xywh=[x,y,w,h],offset=[(x+.5)/size,(y+.5)/size],scale=[(w-1)/size,(h-1)/size])
        pixels+=w*h
    return dict(size=size,padding=pad,rect_texels=pixels,rect_coverage=pixels/size**2,slots=slots)
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('boxes',type=Path);a.add_argument('output',type=Path)
    a.add_argument('--size',type=int,default=8192);a.add_argument('--pad',type=int,default=32)
    p=a.parse_args()
    out=plan(json.loads(p.boxes.read_text('utf-8-sig')),p.size,p.pad)
    with p.output.open('x',encoding='utf8') as f:json.dump(out,f,ensure_ascii=False,indent=2)
    print(len(out['slots']),'islands,',round(out['rect_coverage']*100,2),'% rectangle coverage')
