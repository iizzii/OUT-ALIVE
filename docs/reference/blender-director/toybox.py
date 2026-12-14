"""Toybox: the building blocks for a toy-world 3D Short in Blender.

Runs INSIDE Blender (4.2 or newer, tested on 5.2). Load it at the top of every connector call (each call starts with a fresh namespace):

    exec(compile(open(r"<path>/kit/toybox.py", encoding="utf-8").read(), "toybox.py", "exec"), globals())

Everything is a simple shape: cubes, cones, cylinders, spheres, flat grids. That is the look.
Nothing here downloads, uploads or reads files outside the paths you pass in.
"""
import bpy, bmesh, math, random, os, time

R = math.radians
FPS = 24


# ---------------------------------------------------------------- scene
def new_scene(name="Short", portrait=True, scale=50):
    """Delete any scene with this name and start an empty one. scale = render size in percent."""
    old = bpy.data.scenes.get(name)
    if old:
        for o in list(old.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        bpy.data.scenes.remove(old)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras, bpy.data.worlds, bpy.data.actions):
        for d in list(coll):
            if d.users == 0:
                coll.remove(d)
    sc = bpy.data.scenes.new(name)
    try:
        bpy.context.window.scene = sc
    except Exception:
        pass
    sc.render.engine = 'BLENDER_EEVEE'
    sc.render.resolution_x, sc.render.resolution_y = (1080, 1920) if portrait else (1920, 1080)
    sc.render.resolution_percentage = scale
    sc.render.fps = FPS
    sc.view_settings.view_transform = 'Standard'
    sc.render.image_settings.file_format = 'PNG'
    try:
        sc.eevee.use_raytracing = True
        sc.eevee.taa_render_samples = 32
    except Exception:
        pass
    MATS.clear()
    return sc


def _col():
    return bpy.context.scene.collection


# ---------------------------------------------------------------- colour
def lin(hexc):
    """'#RRGGBB' to Blender's linear RGBA."""
    h = hexc.lstrip('#')
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple((x / 12.92) if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c) + (1,)


MATS = {}
PALETTE = {  # name: (hex, roughness). Change these to your brand colours.
    "hero": ("#E0B43A", 0.55), "white": ("#F4EFE6", 0.7), "red": ("#C8402F", 0.7), "dark": ("#1B1B1F", 0.6),
    "navy": ("#1D2A44", 0.7), "eye": ("#FFFFFF", 0.3), "sea": ("#2C8FB5", 0.35), "rock": ("#565B66", 0.9),
    "sand": ("#E8D9B5", 0.9), "grass": ("#6DBE5A", 0.85), "wood": ("#8A5A3B", 0.8), "cloud": ("#FFFFFF", 0.9),
    "storm": ("#3A4352", 0.9), "p1": ("#9AA5B1", 0.8), "p2": ("#C7B8A3", 0.8), "p3": ("#7D8FA3", 0.8),
}


def mat(name, hexc=None, rough=None, glow=0.0):
    """Get or make a plain material. glow > 0 makes it give off a little light (foam, lamps)."""
    if name in MATS:
        return MATS[name]
    if hexc is None:
        hexc, r0 = PALETTE.get(name, ("#FF00FF", 0.7))
        rough = r0 if rough is None else rough
    m = bpy.data.materials.new("T_" + name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = lin(hexc)
    b.inputs["Roughness"].default_value = 0.7 if rough is None else rough
    b.inputs["Emission Color"].default_value = lin(hexc)
    b.inputs["Emission Strength"].default_value = glow
    MATS[name] = m
    return m


def glow_mat(name, hexc, strength=1.0):
    """Pure light colour, no shading. For the sky card, the sun, lightning."""
    if name in MATS:
        return MATS[name]
    m = bpy.data.materials.new("T_" + name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    e = nt.nodes.new("ShaderNodeEmission")
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    e.inputs["Color"].default_value = lin(hexc)
    e.inputs["Strength"].default_value = strength
    nt.links.new(e.outputs[0], o.inputs[0])
    MATS[name] = m
    return m


def bsdf(name):
    return MATS[name].node_tree.nodes["Principled BSDF"]


# ---------------------------------------------------------------- shapes
def _obj(name, bm, m, loc=(0, 0, 0), smooth=True, bevel=0.0, parent=None, scale=None, rot=None):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        try:
            me.set_sharp_from_angle(angle=R(40))   # round things stay round, edges stay crisp
        except Exception:
            pass
    o = bpy.data.objects.new(name, me)
    _col().objects.link(o)
    o.location = loc
    if scale:
        o.scale = scale
    if rot:
        o.rotation_euler = rot
    if m:
        me.materials.append(mat(m) if isinstance(m, str) else m)
    if bevel:
        b = o.modifiers.new("Bevel", 'BEVEL')
        b.width = bevel
        b.segments = 4
    if parent:
        o.parent = parent
    return o


def cone(name, r1, r2, depth, m, loc=(0, 0, 0), seg=48, **kw):
    """Cylinder (r1 == r2), cone (r2 == 0) or tapered tube. Origin at the BASE, so it stands on loc."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg, radius1=r1, radius2=r2, depth=depth)
    bmesh.ops.translate(bm, verts=bm.verts, vec=(0, 0, depth / 2))
    return _obj(name, bm, m, loc, **kw)


def ball(name, r, m, loc=(0, 0, 0), **kw):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=r)
    return _obj(name, bm, m, loc, **kw)


def rock(name, r, m="rock", loc=(0, 0, 0), sub=2, **kw):
    """A faceted ball. Squash it with scale=(x, y, z) for rocks and hills."""
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=r)
    return _obj(name, bm, m, loc, smooth=False, **kw)


def box(name, size, m, loc=(0, 0, 0), **kw):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=size)
    return _obj(name, bm, m, loc, smooth=False, **kw)


def plane(name, size, m, loc=(0, 0, 0), segs=1, **kw):
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=segs, y_segments=segs, size=size)
    return _obj(name, bm, m, loc, smooth=False, **kw)


def holder(name, loc=(0, 0, 0), parent=None):
    """An empty to group and move several shapes at once."""
    o = bpy.data.objects.new(name, None)
    _col().objects.link(o)
    o.location = loc
    o.empty_display_size = 0.2
    if parent:
        o.parent = parent
    return o


# ---------------------------------------------------------------- keyframes
def key(o, path, f, val=None, idx=-1):
    """Set (optional) and keyframe one property on frame f."""
    if val is not None:
        if idx >= 0:
            getattr(o, path)[idx] = val
        else:
            setattr(o, path, val)
    o.keyframe_insert(path, frame=f, index=idx)


def key_input(socket, f, val):
    socket.default_value = val
    socket.keyframe_insert("default_value", frame=f)


def hide_until(o, f_show, f_hide=None, away=(0, 0, -60)):
    """Park an object far below the world until f_show (and again from f_hide). Cheaper than visibility keys.
    Call it right after placing the object, before any other location keys: home is its current location."""
    home = tuple(o.location)
    key(o, "location", 1, away)
    key(o, "location", f_show - 1, away)
    key(o, "location", f_show, home)
    if f_hide:
        key(o, "location", f_hide - 1, home)
        key(o, "location", f_hide, away)


def pop_in(o, f, overshoot=1.14):
    """Grow from nothing to the object's own scale with a little bounce, over 7 frames.
    Call it after setting the object's scale, and do not key scale on frame 1 afterwards (pose() keys scale)."""
    s = tuple(o.scale)
    key(o, "scale", 1, (0, 0, 0))
    key(o, "scale", f, (0, 0, 0))
    key(o, "scale", f + 4, tuple(v * overshoot for v in s))
    key(o, "scale", f + 7, s)


# ---------------------------------------------------------------- characters
def character(name, color="hero", size=0.30, loc=(0, 0, 0), hat=True, facing_y=-1):
    """A cube with eyes and feet. loc is where its FEET stand. Returns a dict of its parts.

    Faces -Y (towards a camera placed at negative Y) by default.
    """
    x, y, z = loc
    body = box(name, 2 * size, color, loc=(x, y, z + size), bevel=0.07 * size / 0.30)
    c = {"body": body, "size": size, "home": (x, y, z + size), "eyes": [], "pupils": []}
    for sx in (-0.4 * size, 0.4 * size):
        c["eyes"].append(ball(name + "_Eye", 0.28 * size, "eye", loc=(sx, -size, 0.23 * size), parent=body))
        c["pupils"].append(ball(name + "_Pupil", 0.14 * size, "dark", loc=(sx * 1.08, -size - 0.22 * size, 0.28 * size), parent=body))
    for sx in (-0.43 * size, 0.43 * size):
        box(name + "_Foot", 0.4 * size, "dark", loc=(sx, -0.17 * size, -size - 0.07 * size), bevel=0.02, parent=body, scale=(1, 1.4, 0.6))
    if hat:
        c["hat"] = bowler(name + "_Hat", parent=body, loc=(0, 0, size), s=size / 0.30)
        c["hat"].rotation_euler = (R(-6), R(5), 0)
    return c


def bowler(name, parent=None, loc=(0, 0, 0), s=1.0, color="navy", band="hero"):
    root = holder(name, loc, parent)
    cone(name + "_Brim", 0.36 * s, 0.36 * s, 0.05 * s, color, bevel=0.02, parent=root)
    cone(name + "_Crown", 0.21 * s, 0.19 * s, 0.2 * s, color, loc=(0, 0, 0.04 * s), bevel=0.03, parent=root)
    cone(name + "_Band", 0.215 * s, 0.212 * s, 0.05 * s, band, loc=(0, 0, 0.06 * s), parent=root)
    return root


def _lift(size, deg):
    # a cube turns around its middle, so a tilted cube needs lifting or a corner sinks into the floor
    return size * (math.cos(R(abs(deg))) + math.sin(R(abs(deg))) - 1)


def pose(c, f, tilt=0, turn=0, up=0.0, squash=1.0):
    """tilt = look up (negative) or down, turn = face left or right, in degrees. squash < 1 flattens."""
    b, s = c["body"], c["size"]
    hx, hy, hz = c["home"]
    key(b, "rotation_euler", f, (R(tilt), 0, R(turn)))
    key(b, "location", f, (hx, hy, hz + _lift(s, tilt) + up))
    key(b, "scale", f, (1 / math.sqrt(squash), 1 / math.sqrt(squash), squash))


def hop(c, f, tilt=0, turn=0, height=0.4):
    """Crouch, jump, land, settle: 17 frames."""
    pose(c, f, tilt, turn)
    pose(c, f + 3, tilt, turn, -0.03, 0.85)
    pose(c, f + 8, tilt, turn, height, 1.12)
    pose(c, f + 13, tilt, turn, -0.02, 0.88)
    pose(c, f + 17, tilt, turn)


def blink(c, f):
    for p in c["eyes"] + c["pupils"]:
        key(p, "scale", f - 1, (1, 1, 1))
        key(p, "scale", f + 1, (1, 1, 0.08))
        key(p, "scale", f + 3, (1, 1, 1))


def look(c, f, dx=0.0, dz=0.0):
    """Move the pupils inside the eyes (dx, dz in body units, about +-0.03)."""
    for p, e in zip(c["pupils"], c["eyes"]):
        key(p, "location", f, (e.location.x * 1.08 + dx, p.location.y, 0.28 * c["size"] + dz))


# ---------------------------------------------------------------- props
def cloud(name, loc, m="cloud", s=1.0):
    root = holder(name, loc)
    for i, (x, z, r) in enumerate(((-0.7, 0, 0.5), (0, 0.15, 0.7), (0.75, 0, 0.55), (0.3, -0.1, 0.5), (-0.3, -0.12, 0.45))):
        ball(f"{name}_{i}", r * s, m, loc=(x * s, 0, z * s), parent=root, scale=(1, 0.6, 0.8))
    return root


def boat(name, loc, crew=("p1", "p2", "p3")):
    """A little sailing boat with cube passengers. Returns (root, [passengers])."""
    root = holder(name, loc)
    box(name + "_Hull", 1.0, "wood", bevel=0.12, parent=root, scale=(1.5, 0.55, 0.3), loc=(0, 0, 0.08))
    cone(name + "_Mast", 0.03, 0.03, 1.3, "wood", loc=(0.1, 0.05, 0.2), seg=12, parent=root)
    cone(name + "_Sail", 0.5, 0.0, 0.95, "white", loc=(0.1, 0.07, 0.5), seg=3, parent=root, smooth=False, scale=(1, 0.08, 1), rot=(0, 0, R(30)))
    people = []
    n = len(crew)
    for i, m in enumerate(crew):
        px = -0.5 + i * (1.0 / max(1, n - 1))
        p = box(f"{name}_P{i}", 0.3, m, loc=(px, -0.02, 0.38), bevel=0.04, parent=root)
        for sx in (-0.07, 0.07):
            ball("PEye", 0.05, "eye", loc=(sx, -0.15, 0.03), parent=p)
            ball("PPupil", 0.025, "dark", loc=(sx, -0.19, 0.03), parent=p)
        people.append(p)
    return root, people


def striped_tower(name, loc=(0, 0, 0), bands=5, band_h=0.62, r_base=0.60, r_top=0.40, colors=("red", "white")):
    """A banded tower (lighthouse, chimney, rocket body). Returns (root, [pieces], top_height)."""
    root = holder(name, loc)
    pieces = []
    for i in range(bands):
        a = r_base + (r_top - r_base) * i / bands
        b = r_base + (r_top - r_base) * (i + 1) / bands
        pieces.append(cone(f"{name}_{i+1}", a, b, band_h, colors[i % len(colors)], loc=(0, 0, i * band_h), bevel=0.03, parent=root))
    return root, pieces, bands * band_h


def sea(name="Sea", size=28, loc=(0, 6, 0), waves=0.05, m="sea"):
    """A wavy sea. Returns (object, [wave modifiers]); key the modifiers' height for calm to storm."""
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=220, y_segments=220, size=size)
    o = _obj(name, bm, m, loc)
    mods = []
    for nm, ux, width, speed in (("WaveX", True, 2.6, 0.06), ("WaveY", False, 1.7, 0.045)):
        w = o.modifiers.new(nm, 'WAVE')
        w.use_x, w.use_y, w.use_cyclic = ux, not ux, True
        w.width, w.narrowness, w.speed, w.time_offset, w.height = width, 1.6, speed, -400, waves
        mods.append(w)
    return o, mods


def rain(name="Rain", drops=2400, area=(-5.5, 5.5, -11.5, 3), height=80, m=None):
    """One mesh of thin streaks. Move it down over the shot to make it fall (see fall())."""
    m = m or glow_mat("rain", "#C9DCEB", 0.9)
    verts, faces = [], []
    x0, x1, y0, y1 = area
    for _ in range(drops):
        x, y, z = random.uniform(x0, x1), random.uniform(y0, y1), random.uniform(0, height)
        L = random.uniform(0.35, 0.7)
        sh = 0.22 * L
        n = len(verts)
        verts += [(x, y, z), (x + 0.012, y, z), (x + 0.012 + sh, y, z + L), (x + sh, y, z + L)]
        faces.append((n, n + 1, n + 2, n + 3))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.materials.append(m)
    o = bpy.data.objects.new(name, me)
    _col().objects.link(o)
    o.location = (500, 0, 0)
    return o


def fall(rain_obj, f_start, f_end, drop=76):
    """Rain on screen from f_start to f_end, falling the whole time."""
    bpy.context.preferences.edit.keyframe_new_interpolation_type = 'LINEAR'
    key(rain_obj, "location", f_start - 1, (500, 0, 0))
    key(rain_obj, "location", f_start, (0, 0, 14))
    key(rain_obj, "location", f_end - 1, (0, 0, 14 - drop))
    key(rain_obj, "location", f_end, (500, 0, 0))
    bpy.context.preferences.edit.keyframe_new_interpolation_type = 'BEZIER'


def bolt(name, loc):
    """A zig-zag lightning bolt, hidden (scale 0) until strike()."""
    root = holder(name, loc)
    pts = [(0, 9.5), (-0.5, 8.0), (0.2, 7.2), (-0.6, 5.6), (0.1, 4.9), (-0.4, 3.2), (0.0, 1.5)]
    m = glow_mat("bolt", "#FFFFFF", 6.0)
    for i in range(len(pts) - 1):
        (x1, z1), (x2, z2) = pts[i], pts[i + 1]
        d = math.hypot(x2 - x1, z2 - z1)
        c = box(f"{name}_{i}", 1.0, m, loc=((x1 + x2) / 2, 0, (z1 + z2) / 2), parent=root, scale=(0.13 - i * 0.012, 0.05, d * 1.05))
        c.rotation_euler = (0, math.atan2(x2 - x1, z2 - z1), 0)
    root.scale = (0, 0, 0)
    key(root, "scale", 1, (0, 0, 0))
    return root


# ---------------------------------------------------------------- sky, light, time of day
TIMES = {  # sky colour, world light, sun energy, sun colour, sun angle (x, z deg), fill energy, sea colour, wave height
    "day":   ("#8FD0EE", 0.55, 3.2, (1, 0.95, 0.85), (48, -35), 250, "#2C8FB5", 0.09),
    "storm": ("#0D1622", 0.30, 0.5, (0.5, 0.65, 1.0), (40, 30), 300, "#1C5673", 0.42),
    "dawn":  ("#F3B48C", 1.00, 2.2, (1, 0.7, 0.5), (72, 150), 700, "#5FA3C4", 0.035),
    "night": ("#101A33", 0.25, 0.4, (0.6, 0.7, 1.0), (60, 20), 200, "#173A57", 0.05),
}


def sky_and_lights():
    """A flat sky card behind everything, a sun, a soft fill and a flash light for lightning."""
    sc = bpy.context.scene
    w = bpy.data.worlds.new("T_World")
    w.use_nodes = True
    sc.world = w
    card = plane("Sky", 60, glow_mat("sky", "#8FD0EE"), loc=(0, 22, 0), rot=(R(90), 0, 0))
    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("T_Sun", 'SUN'))
    _col().objects.link(sun)
    sun.data.angle = R(12)
    fill = bpy.data.objects.new("Fill", bpy.data.lights.new("T_Fill", 'AREA'))
    _col().objects.link(fill)
    fill.data.size = 10
    fill.location = (5, -9, 5)
    fill.rotation_euler = (R(62), 0, R(30))
    flash = bpy.data.objects.new("Flash", bpy.data.lights.new("T_Flash", 'SUN'))
    _col().objects.link(flash)
    flash.rotation_euler = (R(50), 0, R(40))
    flash.data.color = (0.8, 0.88, 1.0)
    flash.data.energy = 0
    return {"world": w, "card": card, "sun": sun, "fill": fill, "flash": flash,
            "sky": MATS["sky"].node_tree.nodes["Emission"].inputs["Color"]}


def time_of_day(L, f, name, sea_mods=None):
    """Key the whole look to a preset on frame f. Key two presets a few frames apart to cut, far apart to fade."""
    skyc, world_s, sun_e, sun_col, (sx, sz), fill_e, seac, wave_h = TIMES[name]
    bg = L["world"].node_tree.nodes["Background"]
    key_input(L["sky"], f, lin(skyc))
    key_input(bg.inputs[0], f, lin(skyc))
    key_input(bg.inputs[1], f, world_s)
    key(L["sun"].data, "energy", f, sun_e)
    key(L["sun"].data, "color", f, sun_col)
    key(L["sun"], "rotation_euler", f, (R(sx), 0, R(sz)))
    key(L["fill"].data, "energy", f, fill_e)
    if "sea" in MATS:
        key_input(bsdf("sea").inputs["Base Color"], f, lin(seac))
    for i, m in enumerate(sea_mods or []):
        key(m, "height", f, wave_h * (1 if i == 0 else 0.7))


def strike(L, bolt_root, f, storm_sky="#0D1622", lit_sky="#6E82A8", power=4.0):
    """Lightning on frame f: flash, dark, flash. Keep power at 4 or below or the frame turns white."""
    key(L["flash"].data, "energy", f - 1, 0.0)
    key(bolt_root, "scale", f - 1, (0, 0, 0))
    key_input(L["sky"], f - 1, lin(storm_sky))
    for g in range(f, f + 3):
        on = (g - f) != 1
        key(L["flash"].data, "energy", g, power if on else 1.0)
        key(bolt_root, "scale", g, (1, 1, 1) if on else (0, 0, 0))
        key_input(L["sky"], g, lin(lit_sky if on else storm_sky))
    key(L["flash"].data, "energy", f + 3, 0.0)
    key(bolt_root, "scale", f + 3, (0, 0, 0))
    key_input(L["sky"], f + 3, lin(storm_sky))


# ---------------------------------------------------------------- camera
def camera(lens=50):
    sc = bpy.context.scene
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("T_Cam"))
    _col().objects.link(cam)
    cam.data.lens = lens
    sc.camera = cam
    return cam


def shot(cam, f_start, f_end, start, end, tilt=88, pan=0, shake=0.0):
    """One camera move: from start (x, y, z) to end over the shot. tilt 90 = level. shake for storms."""
    bpy.context.preferences.edit.keyframe_new_interpolation_type = 'LINEAR'
    steps = range(f_start, f_end + 1, 2) if shake else (f_start, f_end)
    for f in steps:
        t = (f - f_start) / max(1, f_end - f_start)
        p = [a + (b - a) * t for a, b in zip(start, end)]
        j = [random.uniform(-shake, shake) for _ in range(3)] if shake else [0, 0, 0]
        cam.location = (p[0] + j[0], p[1], p[2] + j[2])
        cam.rotation_euler = (R(tilt + j[1] * 4), 0, R(pan + j[0] * 4))
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)
    bpy.context.preferences.edit.keyframe_new_interpolation_type = 'BEZIER'


# ---------------------------------------------------------------- rendering
def check_frames(frames, folder, scale=50):
    """Render a few stills to look at. Returns seconds per frame. ALWAYS look at them before going on."""
    sc = bpy.context.scene
    old = sc.render.resolution_percentage
    sc.render.resolution_percentage = scale
    os.makedirs(folder, exist_ok=True)
    out = {}
    for f in frames:
        sc.frame_set(f)
        sc.render.filepath = os.path.join(folder, f"check_{f:04d}.png")
        t = time.time()
        bpy.ops.render.render(write_still=True, scene=sc.name)
        out[f] = round(time.time() - t, 2)
    sc.render.resolution_percentage = old
    return out


def render_all(folder, first=None, last=None, scale=100):
    """Render every frame to folder/f_0001.png ... without freezing the connector.

    Inside a live Blender window this renders one frame per timer tick and writes folder/DONE.txt
    (seconds taken) or folder/ERROR.txt when it stops, so poll for those files. In background mode
    (blender -b) it just loops.
    """
    import traceback
    sc = bpy.context.scene
    sc.render.resolution_percentage = scale
    os.makedirs(folder, exist_ok=True)
    for n in ("DONE.txt", "ERROR.txt"):
        p = os.path.join(folder, n)
        if os.path.exists(p):
            os.remove(p)
    if sc.frame_end == 250:
        print("WARNING: frame_end is Blender's default 250. Set sc.frame_end to the last frame from shots.json.")
    first = first or sc.frame_start
    last = last or sc.frame_end
    st = {"f": first, "t0": time.time()}

    def one(f):
        sc.frame_set(f)
        sc.render.filepath = os.path.join(folder, f"f_{f:04d}.png")
        bpy.ops.render.render(write_still=True, scene=sc.name)

    if bpy.app.background:
        for f in range(first, last + 1):
            one(f)
        open(os.path.join(folder, "DONE.txt"), "w").write(str(round(time.time() - st["t0"], 1)))
        return

    def tick():
        try:
            if st["f"] > last:
                open(os.path.join(folder, "DONE.txt"), "w").write(str(round(time.time() - st["t0"], 1)))
                return None
            one(st["f"])
            st["f"] += 1
            return 0.01
        except Exception:
            open(os.path.join(folder, "ERROR.txt"), "w").write(traceback.format_exc())
            return None
    bpy.app.timers.register(tick, first_interval=0.5)
