import bpy, bmesh, math, random, sys, os
from mathutils import Vector

OUT = sys.argv[1]
ONLY = sys.argv[2] if len(sys.argv) > 2 else ''

SKIN = ['#fde0cb', '#f8d3b5', '#f0c09c', '#e3ab85', '#cc916c']
HAIR = ['#1b1612', '#2b1d13', '#3f2a1b', '#5d3a22', '#8a5a34', '#2a2f45', '#63302e', '#b98a55']
CLOTH = ['#ff5f86', '#5f86ff', '#24b896', '#ffa93a', '#8a63ff', '#323852', '#eef0f6', '#ee6b4c', '#2f8a78', '#b996ff']


def lin(h):
    def c(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return (c(int(h[1:3], 16)), c(int(h[3:5], 16)), c(int(h[5:7], 16)), 1)


MATS = {}


def mat(color, rough=0.5, metal=0.0, coat=0.0, emit=0.0):
    k = (color, rough, metal, coat, emit)
    if k not in MATS:
        m = bpy.data.materials.new('m')
        m.use_nodes = True
        b = m.node_tree.nodes['Principled BSDF']
        b.inputs['Base Color'].default_value = lin(color)
        b.inputs['Roughness'].default_value = rough
        b.inputs['Metallic'].default_value = metal
        b.inputs['Coat Weight'].default_value = coat
        if emit:
            b.inputs['Emission Color'].default_value = lin(color)
            b.inputs['Emission Strength'].default_value = emit
        MATS[k] = m
    return MATS[k]


def link(ob, m):
    bpy.context.collection.objects.link(ob)
    if m:
        ob.data.materials.append(m)
    return ob


def smooth(me):
    for p in me.polygons:
        p.use_smooth = True


def ball(loc, scale, m, rot=(0, 0, 0), sub=4):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=1)
    me = bpy.data.meshes.new('b')
    bm.to_mesh(me)
    bm.free()
    smooth(me)
    ob = bpy.data.objects.new('b', me)
    ob.location = loc
    ob.scale = scale
    ob.rotation_euler = rot
    return link(ob, m)


def tube(pts, radius, m, cyclic=False, taper=False):
    cu = bpy.data.curves.new('c', 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = radius
    cu.bevel_resolution = 6
    cu.use_fill_caps = True
    sp = cu.splines.new('BEZIER')
    sp.bezier_points.add(len(pts) - 1)
    for i, p in enumerate(pts):
        bp = sp.bezier_points[i]
        bp.co = p
        bp.handle_left_type = bp.handle_right_type = 'AUTO'
        if taper and i in (0, len(pts) - 1):
            bp.radius = 0.55
    sp.use_cyclic_u = cyclic
    ob = link(bpy.data.objects.new('c', cu), m)
    if not cyclic:
        ball(pts[0], (radius * (0.55 if taper else 1),) * 3, m, sub=3)
        ball(pts[-1], (radius * (0.55 if taper else 1),) * 3, m, sub=3)
    return ob


def fuse(blobs, m, voxel=0.035, smooth_it=8):
    bm = bmesh.new()
    for loc, sc in blobs:
        tmp = bmesh.new()
        bmesh.ops.create_icosphere(tmp, subdivisions=3, radius=1)
        for v in tmp.verts:
            v.co = Vector((v.co.x * sc[0], v.co.y * sc[1], v.co.z * sc[2])) + Vector(loc)
        me = bpy.data.meshes.new('t')
        tmp.to_mesh(me)
        tmp.free()
        bm.from_mesh(me)
        bpy.data.meshes.remove(me)
    me = bpy.data.meshes.new('f')
    bm.to_mesh(me)
    bm.free()
    ob = link(bpy.data.objects.new('f', me), m)
    r = ob.modifiers.new('r', 'REMESH')
    r.mode = 'VOXEL'
    r.voxel_size = voxel
    r.use_smooth_shade = True
    s = ob.modifiers.new('s', 'SMOOTH')
    s.iterations = smooth_it
    s.factor = 0.6
    return ob


def extrude(pts, depth, bevel, m, loc=(0, 0, 0), rot=(0, 0, 0), scale=1.0):
    cu = bpy.data.curves.new('e', 'CURVE')
    cu.dimensions = '2D'
    cu.fill_mode = 'BOTH'
    cu.extrude = depth
    cu.bevel_depth = bevel
    cu.bevel_resolution = 8
    cu.offset = -bevel
    sp = cu.splines.new('POLY')
    sp.points.add(len(pts) - 1)
    for i, (x, y) in enumerate(pts):
        sp.points[i].co = (x, y, 0, 1)
    sp.use_cyclic_u = True
    ob = link(bpy.data.objects.new('e', cu), m)
    ob.location = loc
    ob.rotation_euler = (math.radians(90) + rot[0], rot[1], rot[2])
    ob.scale = (scale, scale, scale)
    return ob


def heart_pts(n=96):
    out = []
    for i in range(n):
        t = i / n * math.tau
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        out.append((x / 16, (y + 2.5) / 16))
    return out


def star_pts(n=5, r0=1.12, r1=0.54):
    out = []
    for i in range(n * 2):
        a = math.pi / 2 + i * math.pi / n
        r = r0 if i % 2 == 0 else r1
        out.append((math.cos(a) * r, math.sin(a) * r - 0.06))
    return out


def puffy(pts, thick, m, loc=(0, 0, 0), rot=(0, 0, 0), scale=1.0, center=(0, 0), rings=14):
    n = len(pts)
    bm = bmesh.new()
    rim = [bm.verts.new((x, 0, z)) for x, z in pts]
    for side in (-1, 1):
        prev = rim
        for k in range(1, rings):
            a = k / rings * math.pi / 2
            u = math.cos(a)
            d = side * thick * math.sin(a) ** 0.8
            cur = [bm.verts.new((center[0] + (x - center[0]) * u, d, center[1] + (z - center[1]) * u)) for x, z in pts]
            for i in range(n):
                bm.faces.new((prev[i], prev[(i + 1) % n], cur[(i + 1) % n], cur[i]))
            prev = cur
        tip = bm.verts.new((center[0], side * thick, center[1]))
        for i in range(n):
            bm.faces.new((prev[i], prev[(i + 1) % n], tip))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new('p')
    bm.to_mesh(me)
    bm.free()
    smooth(me)
    ob = bpy.data.objects.new('p', me)
    ob.location = loc
    ob.rotation_euler = rot
    ob.scale = (scale, scale, scale)
    return link(ob, m)


def heart(thick, m, loc=(0, 0, 0), rot=(0, 0, 0), scale=1.0):
    return puffy(heart_pts(), thick, m, loc, rot, scale, (0, 0.14))


def reset(size, samples, ortho, target, light_scale=1.0):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    MATS.clear()
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 4
    sc.render.resolution_x = sc.render.resolution_y = size
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGBA'
    sc.view_settings.view_transform = 'Standard'
    cam = bpy.data.cameras.new('cam')
    cam.type = 'ORTHO'
    cam.ortho_scale = ortho
    co = bpy.data.objects.new('cam', cam)
    co.location = (0, -10, target)
    co.rotation_euler = (math.radians(90), 0, 0)
    sc.collection.objects.link(co)
    sc.camera = co
    w = bpy.data.worlds.new('w')
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes['Background']
    bg.inputs['Color'].default_value = (0.75, 0.74, 0.85, 1)
    bg.inputs['Strength'].default_value = 0.42
    for loc, energy, size_, col in [((-3.5, -4.5, 3.5), 210, 3.0, (1, 0.95, 0.9)), ((4.5, -3, 0.5), 60, 4.0, (0.8, 0.85, 1)), ((2.5, 3.5, 3.0), 230, 1.5, (1, 0.7, 0.85))]:
        l = bpy.data.lights.new('l', 'AREA')
        l.energy = energy * light_scale
        l.size = size_
        l.color = col
        lo = bpy.data.objects.new('l', l)
        lo.location = loc
        lo.rotation_euler = Vector(loc).to_track_quat('Z', 'Y').to_euler()
        sc.collection.objects.link(lo)


def shoot(name):
    bpy.context.scene.render.filepath = os.path.join(OUT, name + '.png')
    bpy.ops.render.render(write_still=True)


def face_y(x, z):
    u = 1 - (x / 0.8) ** 2 - ((z - 0.3) / 0.9) ** 2
    return -0.74 * math.sqrt(max(u, 0.02))


def on_face(x, z, lift=0.0):
    return (x, face_y(x, z) - lift, z)


def avatar(g, i):
    reset(384, 40, 2.75, 0.18)
    rng = random.Random(1000 * (g == 'm') + i * 77 + 5)
    skin = SKIN[(i * 3 + (g == 'm')) % len(SKIN)]
    hair = HAIR[(i * 5 + 2 * (g == 'm')) % len(HAIR)]
    cloth = CLOTH[(i * 7 + 3 * (g == 'm')) % len(CLOTH)]
    sm = mat(skin, 0.55)
    hm = mat(hair, 0.42, coat=0.2)
    cm = mat(cloth, 0.7)
    dark = mat('#1c1620', 0.12, coat=0.6)
    white = mat('#ffffff', 0.3, emit=0.6)
    male = g == 'm'
    ball((0, 0, 0.3), (0.8, 0.74, 0.9), sm)
    ball((0, -0.03, 0.04), (0.66 if male else 0.6, 0.66, 0.58), sm)
    tube([(0, 0.05, -0.35), (0, 0.05, -0.8)], 0.25 if male else 0.21, sm)
    w = 1.12 if male else 0.96
    fuse([((0, 0.08, -1.22), (w, 0.56, 0.46)), ((0, 0.08, -1.62), (w * 0.98, 0.56, 0.5)), ((-w * 0.6, 0.08, -1.34), (0.44, 0.45, 0.4)), ((w * 0.6, 0.08, -1.34), (0.44, 0.45, 0.4))], cm, 0.05, 6)
    collar = i % 3
    if collar == 0:
        tube([(math.cos(a) * 0.31, math.sin(a) * 0.29 + 0.04, -0.77 + math.sin(a) * 0.07) for a in [k / 12 * math.tau for k in range(12)]], 0.065, cm, True)
    elif collar == 1:
        for s in (-1, 1):
            extrude([(0, 0), (s * 0.34, 0.1), (s * 0.27, -0.2)], 0.015, 0.02, mat('#ffffff', 0.6), (s * 0.04, -0.43, -0.77), (math.radians(-16), 0, 0))
    else:
        tube([(-0.3, -0.24, -0.76), (0, -0.47, -1.02), (0.3, -0.24, -0.76)], 0.06, mat('#ffffff', 0.6))
    for s in (-1, 1):
        ball((s * 0.79, 0.02, 0.2), (0.12, 0.09, 0.17), sm)
        ex, ez = s * 0.29, 0.24
        if i % 4 == 3:
            tube([on_face(ex - 0.11, ez - 0.02, 0.02), on_face(ex, ez + 0.075, 0.035), on_face(ex + 0.11, ez - 0.02, 0.02)], 0.028, dark, taper=True)
        else:
            ball(on_face(ex, ez, -0.015), (0.088, 0.055, 0.118), dark)
            ball(on_face(ex + 0.03, ez + 0.045, 0.055), (0.027, 0.015, 0.027), white, sub=3)
            ball(on_face(ex - 0.028, ez - 0.045, 0.048), (0.012, 0.008, 0.012), white, sub=2)
            if not male:
                tube([on_face(ex - s * 0.02, ez + 0.11, 0.03), on_face(ex + s * 0.09, ez + 0.085, 0.035), on_face(ex + s * 0.15, ez + 0.125, 0.02)], 0.018, dark, taper=True)
        tube([on_face(ex - 0.13, ez + 0.2, 0.01), on_face(ex, ez + 0.245, 0.025), on_face(ex + 0.13, ez + 0.21, 0.01)], 0.034 if male else 0.022, hm, taper=True)
        ball(on_face(s * 0.47, 0.0, -0.028), (0.13, 0.035, 0.075), mat('#f4808f' if skin != SKIN[4] else '#c96a68', 0.6), (0, 0, s * 0.5))
    ball(on_face(0, 0.08, 0.02), (0.072, 0.075, 0.09), sm)
    lip = mat('#b8434f' if not male else '#9c4a4c', 0.35)
    mz = -0.13
    mouth = (i + male) % 3
    if mouth == 0:
        tube([on_face(-0.14, mz + 0.035, 0.005), on_face(0, mz - 0.03, 0.02), on_face(0.14, mz + 0.035, 0.005)], 0.025, lip, taper=True)
    elif mouth == 1:
        pts = [(-0.17, 0.045), (0.17, 0.045)] + [(0.17 * math.cos(a), 0.045 - 0.14 * math.sin(a)) for a in [k / 14 * math.pi for k in range(1, 14)]]
        extrude(pts, 0.02, 0.012, mat('#7d2b36', 0.4), on_face(0, mz, 0.012), (math.radians(-8), 0, 0))
        tube([on_face(-0.11, mz + 0.02, 0.045), on_face(0.11, mz + 0.02, 0.045)], 0.022, mat('#ffffff', 0.25))
    else:
        tube([on_face(-0.11, mz, 0.01), on_face(0.02, mz - 0.025, 0.02), on_face(0.13, mz + 0.045, 0.01)], 0.024, lip, taper=True)
    if male:
        hair_m(i % 6, hm, rng)
    else:
        hair_f(i % 6, hm, rng)
    if i % 5 == 2:
        gm = mat('#23222b' if i % 2 else '#a9762f', 0.25, 0.8)
        for s in (-1, 1):
            r = 0.19
            tube([(s * 0.29 + math.cos(a) * r, -0.8 - 0.02 * math.cos(a) * -s * 0, 0.24 + math.sin(a) * r * 0.92) for a in [k / 16 * math.tau for k in range(16)]], 0.022, gm, True)
            tube([(s * 0.48, -0.8, 0.26), (s * 0.8, -0.3, 0.27), (s * 0.84, 0.0, 0.22)], 0.018, gm)
        tube([(-0.1, -0.8, 0.27), (0, -0.82, 0.31), (0.1, -0.8, 0.27)], 0.018, gm)
    if male and i % 7 == 4:
        for s2 in (-1, 1):
            tube([on_face(0, -0.02, 0.02), on_face(s2 * 0.09, -0.015, 0.03), on_face(s2 * 0.18, -0.065, 0.012)], 0.03, mat(hair, 0.6), taper=True)
    if not male and i % 3 == 1:
        em = mat('#ffcb45', 0.2, 1.0)
        for s in (-1, 1):
            ball((s * 0.83, -0.05, 0.0), (0.055, 0.055, 0.055), em)
    shoot(g + str(i))


def cap(rng, lift=0.0):
    return [((0, 0.14, 0.62 + lift), (0.87, 0.76, 0.68)), ((0, 0.3, 0.36), (0.84, 0.6, 0.72)), ((-0.56, 0.02, 0.66), (0.32, 0.42, 0.4)), ((0.56, 0.02, 0.66), (0.32, 0.42, 0.4))]


def fringe(side, drop=0.0):
    out = []
    for k in range(9):
        t = k / 8
        x = -0.6 + 1.2 * t
        z = 1.03 - drop * 0.5 + side * (x * 0.14) - abs(x) ** 2 * 0.28
        out.append(((x, face_y(x, min(z, 1.05)) * 0.82 - 0.04, z), (0.2, 0.15, 0.17 + drop * 0.35)))
    return out


def hair_f(style, hm, rng):
    side = rng.choice([-1, 1])
    if style == 0:
        b = cap(rng) + fringe(side)
        for s in (-1, 1):
            for k in range(8):
                b.append(((s * (0.76 + k * 0.022), 0.18, 0.4 - k * 0.22), (0.27, 0.36, 0.3)))
        b += [((0, 0.42, -0.35), (0.85, 0.34, 0.8))]
    elif style == 1:
        b = cap(rng) + fringe(side, 0.12)
        for s in (-1, 1):
            b += [((s * 0.72, 0.08, 0.3), (0.3, 0.46, 0.55)), ((s * 0.7, 0.04, -0.1), (0.29, 0.4, 0.3))]
        b += [((0, 0.45, 0.05), (0.86, 0.4, 0.6))]
    elif style == 2:
        b = cap(rng) + fringe(side)
        for k in range(10):
            b.append(((side * (0.62 + 0.4 * math.sin(k / 9 * math.pi * 0.85)), 0.34, 0.72 - k * 0.17), (0.27 - k * 0.012, 0.27, 0.24)))
        ball((side * 0.74, 0.2, 0.76), (0.13, 0.13, 0.13), mat('#ff6f9c', 0.4))
    elif style == 3:
        b = cap(rng) + fringe(side)
        b += [((0, 0.16, 1.27), (0.36, 0.34, 0.29))]
        for s in (-1, 1):
            tube([(s * 0.66, -0.34, 0.66), (s * 0.8, -0.3, 0.2), (s * 0.72, -0.3, -0.22)], 0.05, hm, taper=True)
    elif style == 4:
        b = cap(rng, 0.03) + fringe(side)
        for s in (-1, 1):
            for k in range(8):
                z = 0.45 - k * 0.21
                b.append(((s * (0.8 + 0.1 * math.sin(k * 1.9)), 0.14 + 0.06 * math.cos(k), z), (0.27, 0.34, 0.2)))
                b.append(((s * 0.62, 0.36, z - 0.1), (0.28, 0.28, 0.2)))
        b += [((0, 0.45, -0.3), (0.82, 0.32, 0.78))]
    else:
        b = cap(rng) + fringe(side, 0.04)
        for s in (-1, 1):
            b += [((s * 0.72, 0.04, 0.34), (0.24, 0.4, 0.42))]
        b += [((0, 0.42, 0.22), (0.82, 0.4, 0.52)), ((side * 0.3, -0.56, 0.95), (0.34, 0.16, 0.17))]
    fuse(b, hm, 0.032, 10)


def hair_m(style, hm, rng):
    side = rng.choice([-1, 1])
    base = [((0, 0.15, 0.66), (0.83, 0.74, 0.63)), ((0, 0.3, 0.42), (0.8, 0.58, 0.62))]
    if style == 0:
        b = base + fringe(side, -0.02)
    elif style == 1:
        b = base + [((side * -0.2 + k * side * 0.13, -0.42 + k * 0.03, 1.1 - k * 0.035), (0.3, 0.3, 0.22)) for k in range(5)]
        b += [((0, -0.2, 1.08), (0.6, 0.45, 0.28))]
    elif style == 2:
        b = base + [((0, -0.2, 1.02), (0.56, 0.46, 0.26))]
        for k in range(7):
            x = -0.54 + k * 0.18
            b.append(((x, -0.36 + abs(x) * 0.2, 1.17 - abs(x) * 0.3 + (k % 2) * 0.08), (0.12, 0.14, 0.22)))
    elif style == 3:
        b = [((0, 0.14, 0.64), (0.825, 0.755, 0.65)), ((0, 0.26, 0.44), (0.82, 0.6, 0.6)), ((0, -0.18, 0.96), (0.62, 0.55, 0.27))]
    elif style == 4:
        b = base
        for k in range(80):
            a = rng.uniform(0, math.tau)
            u = rng.uniform(0.05, 1)
            x = math.cos(a) * u * 0.78
            y = math.sin(a) * u * 0.62 + 0.08
            z = 0.68 + 0.62 * math.sqrt(max(1 - (x / 0.86) ** 2 - ((y - 0.1) / 0.78) ** 2, 0))
            if y < -0.4:
                z = max(z, 0.92)
            b.append(((x, y, z), (0.17, 0.17, 0.16)))
    else:
        b = base + fringe(side, 0.14) + [((0, -0.1, 1.04), (0.7, 0.55, 0.28))]
    fuse(b, hm, 0.03, 8 if style == 4 else 10)


def gloss(color):
    return mat(color, 0.18, 0.0, 0.8, 0.06)


def icon(name):
    reset(192, 48, 2.45, 0.0, 0.8)
    r = (0, 0, math.radians(-10))
    if name == 'heart':
        heart(0.42, gloss('#19e39a'), rot=r, scale=1.08)
    elif name == 'x':
        for s in (-1, 1):
            tube([(-0.72, 0, -0.72 * s), (0.72, 0, 0.72 * s)], 0.27, gloss('#ff3f6e'))
    elif name == 'star':
        puffy(star_pts(), 0.36, gloss('#2fc4ff'), rot=r)
    elif name == 'rewind':
        m = gloss('#ffc22e')
        pts = [(math.cos(a) * 0.72, 0, math.sin(a) * 0.72 - 0.04) for a in [math.radians(150 - k * 27) for k in range(11)]]
        tube(pts, 0.19, m)
        extrude([(-1.12, 0.12), (-0.24, 0.2), (-0.78, 0.92)], 0.1, 0.09, m)
    elif name == 'flame':
        pts = [(0.05, 1.12), (0.3, 0.78), (0.42, 0.5), (0.6, 0.66), (0.82, 0.24), (0.86, -0.22), (0.66, -0.7), (0.3, -0.98), (-0.12, -1.02), (-0.54, -0.86), (-0.82, -0.48), (-0.86, -0.02), (-0.66, 0.38), (-0.5, 0.2), (-0.38, 0.58), (-0.18, 0.86)]
        extrude(pts, 0.14, 0.16, gloss('#ff4d67'))
        extrude([(x * 0.5, y * 0.5 - 0.38) for x, y in pts], 0.14, 0.09, gloss('#ffc53d'), loc=(0, -0.22, 0))
    elif name == 'compass':
        ring = [(math.cos(a) * 0.9, 0, math.sin(a) * 0.9) for a in [k / 24 * math.tau for k in range(24)]]
        tube(ring, 0.15, gloss('#8a63ff'), True)
        ball((0, 0.14, 0), (0.86, 0.1, 0.86), mat('#efeaff', 0.3, coat=0.5))
        extrude([(0.46, 0.46), (-0.15, 0.15), (0.13, -0.13)], 0.06, 0.05, gloss('#ff4d67'), loc=(0, -0.12, 0))
        extrude([(-0.46, -0.46), (0.15, -0.15), (-0.13, 0.13)], 0.06, 0.05, gloss('#5b4bd6'), loc=(0, -0.12, 0))
    elif name == 'like':
        heart(0.42, gloss('#ffb21f'), rot=r, scale=1.06)
    elif name == 'love':
        heart(0.42, gloss('#ff4d80'), rot=r, scale=1.06)
    elif name == 'chat':
        m = gloss('#2fb8ff')
        pts = [(math.cos(a) * 1.0, math.sin(a) * 0.78 + 0.12) for a in [math.radians(250 + k * 320 / 40) for k in range(41)]]
        pts.append((-0.82, -0.94))
        extrude(pts, 0.13, 0.16, m)
        for x in (-0.42, 0, 0.42):
            ball((x, -0.32, 0.12), (0.13, 0.1, 0.13), mat('#ffffff', 0.3, emit=0.3))
    elif name == 'person':
        m = gloss('#ff6f9c')
        ball((0, 0, 0.46), (0.5, 0.45, 0.5), m)
        fuse([((0, 0, -0.66), (0.86, 0.45, 0.46)), ((0, 0, -0.82), (0.9, 0.45, 0.3))], m, 0.04, 6)
    elif name == 'duo':
        heart(0.44, gloss('#ff3f7a'), loc=(-0.2, 0, 0.06), rot=(0, math.radians(-16), math.radians(-14)), scale=0.82)
        heart(0.44, gloss('#9b6bff'), loc=(0.52, -0.5, -0.42), rot=(0, math.radians(18), math.radians(12)), scale=0.5)
        for x, z, s, c in [(0.82, 0.72, 0.16, '#ffc53d'), (-0.92, -0.62, 0.13, '#2fc4ff')]:
            puffy(star_pts(), 0.36, gloss(c), loc=(x, -0.3, z), scale=s)
    shoot('i_' + name)


def deco(i):
    reset(540, 32, 8.0, 0.0, 2.2)
    rng = random.Random(40 + i)
    cols = ['#ff6fa3', '#ffd166', '#7bdff2', '#c9a7ff', '#ffffff', '#ff8a5c']
    slots = [(-3.1, 3.0), (2.9, 3.3), (-3.3, 0.6), (3.2, 0.9), (-2.7, -2.4), (2.8, -2.0), (0.4, 3.5), (-0.6, -3.4)]
    for k, (x, z) in enumerate(slots):
        x += rng.uniform(-0.3, 0.3)
        z += rng.uniform(-0.3, 0.3)
        m = mat(rng.choice(cols), 0.22, 0.0, 0.7, 0.08)
        s = rng.uniform(0.34, 0.6)
        rot = (rng.uniform(-0.4, 0.4), rng.uniform(-0.5, 0.5), rng.uniform(-0.6, 0.6))
        kind = (k + i) % 4
        if kind == 0:
            heart(0.42, m, (x, 0, z), rot, s)
        elif kind == 1:
            puffy(star_pts(), 0.36, m, (x, 0, z), rot, s)
        elif kind == 2:
            tube([(x + math.cos(a) * s, math.sin(a) * s * 0.55, z + math.sin(a) * s * 0.85) for a in [j / 16 * math.tau for j in range(16)]], s * 0.28, m, True)
        else:
            ball((x, 0, z), (s * 0.7,) * 3, m)
    shoot('d' + str(i))


jobs = [('av', 'f', i) for i in range(20)] + [('av', 'm', i) for i in range(20)]
jobs += [('ic', n) for n in ['heart', 'x', 'star', 'rewind', 'flame', 'compass', 'like', 'love', 'chat', 'person', 'duo']]
jobs += [('dc', i) for i in range(3)]
os.makedirs(OUT, exist_ok=True)
for j in jobs:
    key = j[1] + str(j[2]) if j[0] == 'av' else ('i_' + j[1] if j[0] == 'ic' else 'd' + str(j[1]))
    if ONLY and key not in ONLY.split(','):
        continue
    if j[0] == 'av':
        avatar(j[1], j[2])
    elif j[0] == 'ic':
        icon(j[1])
    else:
        deco(j[1])
