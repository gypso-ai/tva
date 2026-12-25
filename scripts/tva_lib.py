"""Shared helpers for the Miss Minutes / TVA Blender build."""
import bpy
import bmesh
import math
from mathutils import Vector, Matrix, Euler

# ----------------------------------------------------------------------------
# Colour / materials
# ----------------------------------------------------------------------------

def _srgb_to_lin(c):
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_rgba(h, a=1.0):
    h = h.lstrip('#')
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return (_srgb_to_lin(r), _srgb_to_lin(g), _srgb_to_lin(b), a)


def set_principled(bsdf, color=None, rough=None, metallic=None, emission=None,
                   emission_strength=None, specular=None, alpha=None):
    if color is not None:
        bsdf.inputs['Base Color'].default_value = color
    if rough is not None:
        bsdf.inputs['Roughness'].default_value = rough
    if metallic is not None:
        bsdf.inputs['Metallic'].default_value = metallic
    if 'Specular IOR Level' in bsdf.inputs and specular is not None:
        bsdf.inputs['Specular IOR Level'].default_value = specular
    if emission is not None and 'Emission Color' in bsdf.inputs:
        bsdf.inputs['Emission Color'].default_value = emission
    if emission_strength is not None and 'Emission Strength' in bsdf.inputs:
        bsdf.inputs['Emission Strength'].default_value = emission_strength
    if alpha is not None:
        bsdf.inputs['Alpha'].default_value = alpha


def mat_principled(name, hexcol, rough=0.82, metallic=0.0, emission=0.22,
                   emission_hex=None, specular=0.18, alpha=1.0):
    """Soft toon material: diffuse colour kept vivid by a little self emission."""
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get('Principled BSDF')
    col = hex_rgba(hexcol, 1.0)
    em = hex_rgba(emission_hex, 1.0) if emission_hex else col
    set_principled(bsdf, color=col, rough=rough, metallic=metallic, emission=em,
                   emission_strength=emission, specular=specular, alpha=alpha)
    if alpha < 1.0:
        try:
            m.surface_render_method = 'BLENDED'
        except Exception:
            pass
        try:
            m.blend_method = 'BLEND'
        except Exception:
            pass
    return m


def mat_emit(name, hexcol, strength=1.0, alpha=1.0, backface_cull=False):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    em = nt.nodes.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = hex_rgba(hexcol, 1.0)
    em.inputs['Strength'].default_value = strength
    if alpha >= 1.0:
        nt.links.new(em.outputs[0], out.inputs['Surface'])
    else:
        transp = nt.nodes.new('ShaderNodeBsdfTransparent')
        mix = nt.nodes.new('ShaderNodeMixShader')
        mix.inputs[0].default_value = alpha
        nt.links.new(transp.outputs[0], mix.inputs[1])
        nt.links.new(em.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs['Surface'])
        try:
            m.surface_render_method = 'BLENDED'
        except Exception:
            pass
        try:
            m.blend_method = 'BLEND'
        except Exception:
            pass
    if backface_cull:
        m.use_backface_culling = True
    return m


def mat_tex_emit(name, image, strength=1.0, alpha_from_image=True, alpha_scale=1.0):
    """Unlit texture material (images are in sRGB)."""
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    em = nt.nodes.new('ShaderNodeEmission')
    em.inputs['Strength'].default_value = strength
    tex = nt.nodes.new('ShaderNodeTexImage')
    tex.image = image
    tex.interpolation = 'Linear'
    tex.extension = 'CLIP'
    nt.links.new(tex.outputs['Color'], em.inputs['Color'])
    if alpha_from_image:
        transp = nt.nodes.new('ShaderNodeBsdfTransparent')
        mix = nt.nodes.new('ShaderNodeMixShader')
        if alpha_scale != 1.0:
            mul = nt.nodes.new('ShaderNodeMath')
            mul.operation = 'MULTIPLY'
            mul.inputs[1].default_value = alpha_scale
            nt.links.new(tex.outputs['Alpha'], mul.inputs[0])
            nt.links.new(mul.outputs[0], mix.inputs[0])
        else:
            nt.links.new(tex.outputs['Alpha'], mix.inputs[0])
        nt.links.new(transp.outputs[0], mix.inputs[1])
        nt.links.new(em.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs['Surface'])
        try:
            m.surface_render_method = 'BLENDED'
        except Exception:
            pass
        try:
            m.blend_method = 'BLEND'
        except Exception:
            pass
    else:
        nt.links.new(em.outputs[0], out.inputs['Surface'])
    return m


# ----------------------------------------------------------------------------
# Object helpers
# ----------------------------------------------------------------------------

def link(obj, coll):
    coll.objects.link(obj)
    return obj


def new_empty(name, coll, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1), size=0.2):
    e = bpy.data.objects.new(name, None)
    e.empty_display_size = size
    coll.objects.link(e)
    if parent is not None:
        e.parent = parent
    e.location = loc
    e.rotation_euler = rot
    e.scale = scale
    return e


def mesh_object(name, verts, faces, mat, coll, parent=None, loc=(0, 0, 0), smooth=True,
                rot=(0, 0, 0)):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.validate(verbose=False)
    me.update()
    if mat is not None:
        me.materials.append(mat)
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    ob.location = loc
    ob.rotation_euler = rot
    return ob


def add_hull(obj, thickness, hull_mat):
    """Inverted-hull toon outline (renders only the flipped back faces)."""
    me = obj.data
    mats = [m.name for m in me.materials if m]
    if hull_mat.name not in mats:
        me.materials.append(hull_mat)
    idx = [m.name for m in me.materials].index(hull_mat.name)
    mod = obj.modifiers.new('Outline', 'SOLIDIFY')
    mod.thickness = thickness
    mod.offset = 1.0
    mod.use_flip_normals = True
    mod.use_rim = False
    mod.material_offset = idx
    mod.use_quality_normals = True
    return obj


def ellipsoid(name, loc, radii, mat, coll, parent=None, rot=(0, 0, 0), seg=28, rings=18,
              hull=None, hull_mat=None, smooth=True):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=rings, radius=1.0)
    bmesh.ops.scale(bm, vec=Vector(radii), verts=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if mat is not None:
        me.materials.append(mat)
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    ob.location = loc
    ob.rotation_euler = rot
    if hull:
        add_hull(ob, hull, hull_mat)
    return ob


def disk_y(name, radius, depth, bevel, mat, coll, parent=None, loc=(0, 0, 0), seg=72,
           hull=None, hull_mat=None):
    """A coin/disk whose axis runs along Y (faces the front camera)."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg,
                          radius1=radius, radius2=radius, depth=depth)
    # Z axis -> Y axis
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90), 3, 'X'),
                     verts=bm.verts)
    if bevel > 0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=4, affect='EDGES',
                        profile=0.5, clamp_overlap=True)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    for p in me.polygons:
        p.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    ob.location = loc
    if hull:
        add_hull(ob, hull, hull_mat)
    return ob


def prism_y(name, pts, mat, coll, parent=None, loc=(0, 0, 0), depth=0.03, rot=(0, 0, 0),
            smooth=False):
    """Extrude a 2D polygon (x,z) along Y (centered)."""
    n = len(pts)
    verts = [(x, -depth / 2, z) for x, z in pts] + [(x, depth / 2, z) for x, z in pts]
    faces = [tuple(range(n)), tuple(range(n, 2 * n))[::-1]]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    return mesh_object(name, verts, faces, mat, coll, parent=parent, loc=loc, smooth=smooth, rot=rot)


def capsule_2d(name, p1, p2, r, mat, coll, parent=None, loc=(0, 0, 0), depth=0.03,
               end_seg=6, rot=(0, 0, 0)):
    """A rounded 2D capsule between two (x,z) points, extruded along Y."""
    x1, z1 = p1
    x2, z2 = p2
    dx, dz = x2 - x1, z2 - z1
    L = math.hypot(dx, dz)
    if L < 1e-6:
        ang = 0.0
    else:
        ang = math.atan2(dz, dx)
    pts = []
    # semicircle at p2
    for i in range(end_seg + 1):
        a = ang - math.pi / 2 + math.pi * i / end_seg
        pts.append((x2 + r * math.cos(a), z2 + r * math.sin(a)))
    # semicircle at p1
    for i in range(end_seg + 1):
        a = ang + math.pi / 2 + math.pi * i / end_seg
        pts.append((x1 + r * math.cos(a), z1 + r * math.sin(a)))
    return prism_y(name, pts, mat, coll, parent=parent, loc=loc, depth=depth, rot=rot, smooth=True)


def circle_pts(rx, rz, n=40, cx=0.0, cz=0.0, phase=0.0):
    return [(cx + rx * math.cos(phase + 2 * math.pi * i / n),
             cz + rz * math.sin(phase + 2 * math.pi * i / n)) for i in range(n)]


def quad_bezier(p0, p1, p2, n=24):
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
        z = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
        out.append((x, z))
    return out


def poly_curve(name, pts, radius, mat, coll, parent=None, loc=(0, 0, 0), cyclic=False,
               bevel_res=3, radii=None, caps=True, rot=(0, 0, 0)):
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    cu.fill_mode = 'FULL'
    cu.bevel_depth = radius
    cu.bevel_resolution = bevel_res
    cu.resolution_u = 1
    cu.use_fill_caps = caps
    sp = cu.splines.new('POLY')
    sp.points.add(len(pts) - 1)
    for i, p in enumerate(pts):
        if len(p) == 2:
            sp.points[i].co = (p[0], 0.0, p[1], 1.0)
        else:
            sp.points[i].co = (p[0], p[1], p[2], 1.0)
        if radii is not None:
            sp.points[i].radius = radii[i]
    sp.use_cyclic_u = cyclic
    ob = bpy.data.objects.new(name, cu)
    coll.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    ob.location = loc
    ob.rotation_euler = rot
    if mat is not None:
        cu.materials.append(mat)
    return ob


def bezier_two_point_curve(name, p0, p1, h0, h1, radius, mat, coll, parent=None,
                           loc=(0, 0, 0), res=16, bevel_res=4, caps=True):
    """A 2-point cubic bezier tube. h0/h1 are handles for point 0 / point 1."""
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    cu.fill_mode = 'FULL'
    cu.bevel_depth = radius
    cu.bevel_resolution = bevel_res
    cu.resolution_u = res
    cu.use_fill_caps = caps
    sp = cu.splines.new('BEZIER')
    sp.bezier_points.add(1)
    b0, b1 = sp.bezier_points[0], sp.bezier_points[1]
    b0.co = Vector(p0)
    b0.handle_left = Vector(p0) - (Vector(h0) - Vector(p0))
    b0.handle_right = Vector(h0)
    b1.co = Vector(p1)
    b1.handle_left = Vector(h1)
    b1.handle_right = Vector(p1) + (Vector(p1) - Vector(h1))
    b0.handle_left_type = 'FREE'
    b0.handle_right_type = 'FREE'
    b1.handle_left_type = 'FREE'
    b1.handle_right_type = 'FREE'
    ob = bpy.data.objects.new(name, cu)
    coll.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    ob.location = loc
    if mat is not None:
        cu.materials.append(mat)
    return ob


def plane(name, w, h, mat, coll, parent=None, loc=(0, 0, 0), rot=(0, 0, 0)):
    """Quad in XZ plane facing -Y, with 0..1 UVs (u right, v up)."""
    verts = [(-w / 2, 0, -h / 2), (w / 2, 0, -h / 2), (w / 2, 0, h / 2), (-w / 2, 0, h / 2)]
    faces = [(0, 1, 2, 3)]
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    uv = me.uv_layers.new(name='UVMap')
    for loop, co in zip(me.loops, [(0, 0), (1, 0), (1, 1), (0, 1)]):
        uv.data[loop.index].uv = co
    if mat:
        me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    ob.location = loc
    ob.rotation_euler = rot
    return ob


def star_pts(outer=1.0, inner=0.28, n=4, phase=math.pi / 2):
    pts = []
    for i in range(n * 2):
        a = phase + i * math.pi / n
        r = outer if i % 2 == 0 else inner
        pts.append((r * math.cos(a), r * math.sin(a)))
    return pts


def key_modifier(owner, data_path, index, frames, values, interp='BEZIER'):
    """Insert keyframes through keyframe_insert (data_path relative to owner)."""
    for f, v in zip(frames, values):
        # set value via resolving attr path
        _set_attr_path(owner, data_path, index, v)
        owner.keyframe_insert(data_path=data_path, index=index, frame=f)


def _set_attr_path(owner, data_path, index, value):
    # handles simple paths used in this project: "location", "scale",
    # "rotation_euler", "data.body", custom props, node inputs, curve points
    if data_path.startswith('['):
        owner[data_path[2:-2]] = value
        return
    if data_path.startswith('data.'):
        target = owner.data
        path = data_path[5:]
    else:
        target = owner
        path = data_path
    parts = path.split('.')
    cur = target
    for p in parts[:-1]:
        if '[' in p:
            nm, idx = p[:-1].split('[')
            cur = getattr(cur, nm)[int(idx)]
        else:
            cur = getattr(cur, p)
    last = parts[-1]
    if '[' in last:
        nm, idx = last[:-1].split('[')
        getattr(cur, nm)[int(idx)] = value
    else:
        val = getattr(cur, last)
        if index is not None and hasattr(val, '__len__') and not isinstance(val, str):
            val[index] = value
        else:
            setattr(cur, last, value)


def _path_step(cur, token):
    if '[' in token:
        nm, rest = token.split('[', 1)
        key = rest.rstrip(']').strip().strip('"\'')
        container = getattr(cur, nm)
        if key.lstrip('-').isdigit():
            return container[int(key)]
        return container[key]
    return getattr(cur, token)


def get_attr_path(owner, data_path, index=None):
    if data_path.startswith('data.'):
        cur = owner.data
        path = data_path[5:]
    else:
        cur = owner
        path = data_path
    parts = path.split('.')
    for p in parts[:-1]:
        cur = _path_step(cur, p)
    val = _path_step(cur, parts[-1])
    if index is not None and hasattr(val, '__len__') and not isinstance(val, str):
        return val[index]
    return val


class Baker:
    """Dense per-frame keyframe recorder using bulk fcurve writes."""

    def __init__(self):
        self.ch = {}

    def add(self, idblock, data_path, index, frame, value):
        key = (idblock.as_pointer(), data_path, index)
        rec = self.ch.get(key)
        if rec is None:
            rec = [idblock, data_path, index, [], []]
            self.ch[key] = rec
        rec[3].append(frame)
        rec[4].append(float(value))

    def capture(self, idblock, data_path, indices, frame):
        val = get_attr_path(idblock, data_path)
        if indices is None:
            self.add(idblock, data_path, -1, frame, val)
        else:
            for i in indices:
                self.add(idblock, data_path, i, frame, val[i])

    def finish(self):
        made = 0
        failed = []
        for key, (idb, path, index, frames, values) in self.ch.items():
            try:
                if len(frames) == 0:
                    continue
                if idb.animation_data is None:
                    idb.animation_data_create()
                # create the action / fcurve with one key, then bulk-fill it
                idb.keyframe_insert(data_path=path, index=index, frame=int(frames[0]))
                act = idb.animation_data.action
                fcu = self._find_fcurve(act, path, index)
                if fcu is None:
                    failed.append((idb.name, path, index, 'no fcurve'))
                    continue
                kp = fcu.keyframe_points
                n = len(frames)
                if n > 1:
                    kp.add(n - 1)
                co = [0.0] * (2 * n)
                co[0::2] = [f + 1.0 for f in frames]   # 1-based blender frames
                co[1::2] = values
                kp.foreach_set('co', co)
                try:
                    kp.foreach_set('interpolation', [1] * n)  # LINEAR
                except Exception:
                    for k in kp:
                        k.interpolation = 'LINEAR'
                fcu.update()
                made += 1
            except Exception as e:
                failed.append((getattr(idb, 'name', '?'), path, index, repr(e)))
        print(f"Baker: wrote {made} fcurves, failed {len(failed)}")
        for f in failed[:20]:
            print("  FAIL", f)
        return made, failed

    @staticmethod
    def _find_fcurve(act, data_path, index):
        want = 0 if index == -1 else index
        for layer in act.layers:
            for strip in layer.strips:
                for cb in strip.channelbags:
                    for fcu in cb.fcurves:
                        if fcu.data_path == data_path and fcu.array_index == want:
                            return fcu
        return None
