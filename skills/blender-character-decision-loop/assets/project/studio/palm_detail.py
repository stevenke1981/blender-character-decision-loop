"""Bake flexion folds in rest coordinates into the skin's existing non-overlapping UV map."""
import numpy as np


def stroke(offset, along, start, end, width):
    # Softly feather the ends, leaving a slight lip on one edge of the crease.
    t = np.clip((along-start)/(end-start), 0, 1)
    f = np.sin(t*np.pi)**.65
    d = offset / width
    return f*(np.exp(-d*d) - .28*np.exp(-((d-1.45)/1.05)**2))


def pigment(p, digit, bones, shape, skin):
    x, y, z = p.T
    x = x / shape.get('breadth', 1.)
    z = z / shape.get('depth', 1.)
    palm = np.clip((-z-4)/7, 0, 1)
    if digit == 'Palm':
        # Oblique thenar arc, displaced transverse folds and two short wrist creases.
        d = x - (5.4 + .019*(y-24)**2 - 1.7*np.exp(-((y-10)/8)**2))
        line = .225*stroke(d,y,4,59,.88)
        line += .19*stroke(y-(45+.32*x+.004*x*x+1.5*np.sin(.14*x)),x,-31,32,.74)
        line += .205*stroke(y-(59+.20*x+.007*x*x-.75*np.sin(.21*x)),x,-37,18,.78)
        line += .14*stroke(y+3-.003*x*x+.56*np.sin(x*.14),x,-20,21,.76)
        line += .083*stroke(y+7-.004*x*x+.07*x,x,-18,14,.68)
        pad = np.exp(-((x-20)/15)**2-((y-28)/23)**2)+.7*np.exp(-((x+22)/14)**2-((y-36)/27)**2)
        pad += .65*np.exp(-((y-71)/11)**2)
    else:
        line = np.zeros(len(x))
        for k in (2,3):
            a,b,_ = bones[digit+'.'+str(k)]
            axis = np.array((b-a).normalized())
            u = np.cross(axis, (0,0,1))
            u /= np.linalg.norm(u)
            d = p-np.array(a)
            across = d @ u
            offset = d @ axis - .025*across**2
            line += .16*stroke(offset,across,-7.6,7.6,.67)
            line += .07*stroke(offset-2.0,across,-6,6,.6)
        pad = np.zeros(len(x))
    tint = (palm*np.clip((y+12)/22,0,1))[:,None]
    return skin * (1 + tint*np.array([.071,.039,.059]) +
                   (pad*palm)[:,None]*np.array([.078,-.017,.003])
                   - (line*palm)[:,None]*np.array([.72,1.18,1.20]))


def bake(ob, raw, shape, skin):
    import bpy
    mesh = ob.data
    size = 2048
    pixels = np.empty((size,size,4),dtype=np.float32)
    pixels[:,:,:3] = skin
    pixels[:,:,3] = 1.
    co = np.array(raw[0])
    uv = np.empty(2*len(mesh.loops),np.float32)
    mesh.uv_layers.active.data.foreach_get('uv',uv)
    uv = uv.reshape(-1,2)*size-.5
    mesh.calc_loop_triangles()
    # Rasterize the volar surface only. The other islands keep the base skin colour.
    batches = {}
    for tri in mesh.loop_triangles:
        idx = tri.polygon_index
        tag = raw[5][idx]
        if tag == 'Arm' or mesh.polygons[idx].material_index:
            continue
        pts = co[list(tri.vertices)]
        if pts[:,2].min() >= -4 or pts[:,1].max() < -12:
            continue
        a,b,c = uv[list(tri.loops)]
        lo = np.maximum(np.floor(np.minimum(np.minimum(a,b),c)).astype(int)-1,0)
        hi = np.minimum(np.ceil(np.maximum(np.maximum(a,b),c)).astype(int)+2,size)
        yy,xx = np.mgrid[lo[1]:hi[1],lo[0]:hi[0]]
        r,s = b-a,c-a
        det = r[0]*s[1]-r[1]*s[0]
        i = ((xx-a[0])*s[1]-(yy-a[1])*s[0])/det
        j = ((yy-a[1])*r[0]-(xx-a[0])*r[1])/det
        # Keep the first interior hit over any bleed into the gutter.
        inside = np.minimum(np.minimum(i,j),1-i-j)
        keep = inside >= -.09
        bary = np.stack((1-i[keep]-j[keep],i[keep],j[keep]),axis=1)
        batches.setdefault(tag,[]).append((xx[keep],yy[keep],inside[keep],bary@pts))
    for bleed in (True,False):
        for tag, rows in batches.items():
            x,y,edge,p = (np.concatenate(col) for col in zip(*rows))
            use = (edge<0)==bleed
            pixels[y[use],x[use],:3] = pigment(p[use],tag,raw[4],shape,skin)
    image = bpy.data.images.new('Palm folds '+ob.name,width=size,height=size,alpha=False)
    # Byte-backed sRGB images expect encoded components; the model stores linear skin.
    rgb = pixels[:,:,:3]
    np.clip(rgb, 0., 1., out=rgb)
    rgb[:] = np.where(rgb <= .0031308, 12.92*rgb, 1.055*rgb**(1/2.4)-.055)
    image.pixels.foreach_set(pixels.ravel())
    image.update()
    image.pack()
    nodes = mesh.materials[0].node_tree
    tex = nodes.nodes.new('ShaderNodeTexImage')
    tex.image = image
    tex.location = (-560,240)
    nodes.nodes.active = tex
    shader = next(n for n in nodes.nodes if n.type == 'BSDF_PRINCIPLED')
    nodes.links.new(tex.outputs['Color'],shader.inputs['Base Color'])
