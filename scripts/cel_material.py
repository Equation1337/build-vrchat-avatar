"""Blender 5.2. Build an unattached three-tone EEVEE material in scene-linear colors."""
import bpy
from math import isfinite


def build(name="Cel.Fur", colors=((.16,.10,.18),(.51,.28,.26),(.97,.73,.48)),
          cuts=(.23,.58), target=None):
    """Optionally fill a mesh with no existing material slots. Leave render settings alone."""
    if bpy.data.materials.get(name) is not None:
        raise ValueError("Choose a new material name")
    if target is not None and (target.type != "MESH" or target.data.users != 1
                               or len(target.data.materials) or not target.data.is_editable):
        raise ValueError("Use an editable single-user mesh with no slots")
    if len(cuts)!=2 or not (0 < cuts[0] < cuts[1] < 1):
        raise ValueError("Require two increasing thresholds in (0,1)")
    if len(colors)!=3 or any(len(rgb)!=3 or any(not isfinite(v) or not 0<=v<=1
                             for v in rgb) for rgb in colors):
        raise ValueError("Require three scene-linear RGB triples")
    mat = bpy.data.materials.new(name)
    try:
        if not mat.use_nodes:
            mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        def node(kind, x, label):
            n=nt.nodes.new(kind)
            n.location=(x,0)
            n.label=label
            return n
        diffuse=node("ShaderNodeBsdfDiffuse",-780,"White light probe")
        diffuse.inputs["Color"].default_value=(1,1,1,1)
        light=node("ShaderNodeShaderToRGB",-550,"EEVEE only")
        bw=node("ShaderNodeRGBToBW",-330,"Light value")
        palette=node("ShaderNodeValToRGB",-110,"Shadow / base / light")
        palette.width=265
        ramp=palette.color_ramp
        ramp.interpolation="CONSTANT"
        ramp.elements[1].position=cuts[1]
        ramp.elements.new(cuts[0])
        for stop,rgb in zip(ramp.elements,colors):
            stop.color=(*rgb,1.)
        emit=node("ShaderNodeEmission",225,"Palette colors")
        out=node("ShaderNodeOutputMaterial",445,"Surface")
        for a,b in zip([diffuse,light,bw,palette,emit],[light,bw,palette,emit,out]):
            nt.links.new(a.outputs[0],b.inputs[0])
        mat.diffuse_color=(*colors[1],1.)
        if target is not None:
            target.data.materials.append(mat)
    except Exception:
        bpy.data.materials.remove(mat,do_unlink=True)
        raise
    return mat


if __name__=="__main__":
    print("Created unattached EEVEE material",build().name)
