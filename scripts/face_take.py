"""Blender 5.2. Load timestamped, normalized facial samples into a clean relative Key."""
import bpy
import csv
import json
import math
from pathlib import Path


def number(x):
    v=float(x)
    if not math.isfinite(v):
        raise ValueError("Non-finite value")
    return v


def ingest(obj, csv_path, map_path=None, start=1, allow_partial=False, max_gap=.25):
    """No disk writes. Input channels absent on the target require explicit partial mode."""
    if obj.type!="MESH" or obj.data.users!=1 or not obj.data.is_editable:
        raise ValueError("Need a single-user editable mesh")
    keys=obj.data.shape_keys
    if not keys or not keys.use_relative or not keys.is_editable:
        raise ValueError("Need editable relative shape keys")
    ad=keys.animation_data
    if ad and (ad.action or ad.drivers or ad.nla_tracks):
        raise ValueError("Key already animated or driven. Use an isolated take copy")
    if map_path is None:
        map_path=Path(__file__).resolve().parents[1]/"assets"/"face52.json"
    cfg=json.loads(Path(map_path).read_text(encoding="utf-8-sig"))
    with open(csv_path,encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f)
        header=reader.fieldnames or []
        if len(set(header))!=len(header) or "time_s" not in header or "" in header:
            raise ValueError("Need unique column names and time_s")
        data=list(reader)
    if len(data)<2:
        raise ValueError("Need at least two samples")
    sc=bpy.context.scene
    fps=sc.render.fps/sc.render.fps_base
    start=number(start)
    max_gap=number(max_gap)
    used={}
    missing=[]
    for ch in header:
        if ch=="time_s":
            continue
        spec=cfg.get(ch)
        key=keys.key_blocks.get(spec["key"]) if spec else None
        if not key:
            missing.append(ch)
            continue
        if key==keys.reference_key or key.mute or key.slider_min>0 or key.slider_max<1:
            raise ValueError("Need active non-Basis key covering 0..1 for "+ch)
        if key.name in (s[0].name for s in used.values()):
            raise ValueError("Two sources drive "+key.name)
        offset=number(spec.get("neutral",0))
        span=number(spec.get("peak",1))-offset
        tau=number(spec.get("tau_ms",0))*.001
        if span<=1e-6 or tau<0:
            raise ValueError("Invalid calibration for "+ch)
        used[ch]=(key,offset,span,tau)
    if (missing and not allow_partial) or not used:
        raise ValueError("No usable mapping or missing channels: "+str(missing))
    times=[]
    curves={ch:[] for ch in used}
    for i,row in enumerate(data):
        if None in row or any(v is None or v.strip()=="" for v in row.values()):
            raise ValueError("Malformed CSV row "+str(i+2))
        t=number(row["time_s"])
        dt=t-times[-1] if times else 0.
        if i and not (.0001 < dt*fps and dt<=max_gap+1e-9):
            raise ValueError("Unordered, duplicate or missing samples near "+str(t))
        times.append(t)
        for ch,(key,n,span,tau) in used.items():
            x=min(1.,max(0.,(number(row[ch])-n)/span))
            if i and tau:
                x+=(curves[ch][-1]-x)*math.exp(-dt/tau)
            curves[ch].append(x)
    frames=[start+(t-times[0])*fps for t in times]
    if frames[0]<-1048574 or frames[-1]>1048574:
        raise ValueError("Outside Blender time range")
    previous={ch:s[0].value for ch,s in used.items()}
    had_ad=bool(ad)
    try:
        for ch,(key,*_) in used.items():
            for f,x in zip(frames,curves[ch]):
                key.value=x
                if not key.keyframe_insert(data_path="value",frame=f,group="Face"):
                    raise RuntimeError("Insert failed for "+ch)
        ad=keys.animation_data
        act=ad.action
        act.name=obj.name+".FaceTake"
        fc=[c for layer in act.layers for strip in layer.strips
            for bag in strip.channelbags for c in bag.fcurves]
        if len(fc)!=len(used) or any(len(c.keyframe_points)!=len(times) for c in fc):
            raise RuntimeError("Input timestamps collide on Blender timeline")
        for c in fc:
            for p in c.keyframe_points:
                p.interpolation="LINEAR"
            c.update()
        sc.frame_set(sc.frame_current,subframe=sc.frame_subframe)
    except Exception:
        if keys.animation_data:
            failed=keys.animation_data.action
            if had_ad:
                keys.animation_data.action=None
            else:
                keys.animation_data_clear()
            if failed and failed.users==0:
                bpy.data.actions.remove(failed)
        for ch,val in previous.items():
            used[ch][0].value=val
        raise
    return dict(action=act.name,channels=list(used),skipped=missing,samples=len(times),
                start=frames[0],end=frames[-1],fps=fps)
