"""Render expression comparisons in Blender. Geometry comes directly from the two rigs."""

import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

root = Path.cwd()
sys.path.insert(0, str(root))
from gnm_face.recipes import PRESETS  # noqa: E402

output = root / ".work/gallery"
output.mkdir(exist_ok=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 12
scene.cycles.use_denoising = False
scene.cycles.transparent_max_bounces = 20
scene.cycles.max_bounces = 3
scene.render.resolution_x = 576
scene.render.resolution_y = 576
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "WEBP"
scene.render.image_settings.quality = 94
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.view_settings.view_transform = "Standard"
world = scene.world
world.use_nodes = True
nodes = world.node_tree.nodes
nodes.clear()
bg = nodes.new("ShaderNodeBackground")
bg.inputs["Color"].default_value = (0.022, 0.035, 0.058, 1)
out = nodes.new("ShaderNodeOutputWorld")
world.node_tree.links.new(bg.outputs[0], out.inputs["Surface"])
cam = scene.camera
cam.data.type = "ORTHO"
cam.data.clip_start = 0.01
target = bpy.data.objects["Face"]
keys = target.data.shape_keys.key_blocks
poses = {
    "Neutral": {},
    **PRESETS,
    "Grin": {**PRESETS["Smile"], "jaw_drop": 0.55},
    "Wink": {"eyes_closed_l": 1.0, "lip_corner_puller_l": 0.8, "cheek_raiser_l": 0.38},
}
args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
if args:
    poses = {k: poses[k] for k in args}


def look(ob, position, focus):
    ob.location = position
    ob.rotation_euler = (Vector(focus) - ob.location).to_track_quat("-Z", "Y").to_euler()


def render(prefix, label, focus, sign, scale):
    cam.data.ortho_scale = scale
    for view, theta in [("front", 0), ("angle", math.radians(36))]:
        position = Vector(focus) + Vector((-sign * math.sin(theta), sign * math.cos(theta), 0.015))
        look(cam, position, focus)
        scene.render.filepath = str(output / f"{prefix}-{label.replace(' ', '_')}-{view}.webp")
        bpy.ops.render.render(write_still=True)


for name, recipe in poses.items():
    for key in list(keys)[1:]:
        key.value = 0
    if name in PRESETS:
        keys["GNM • " + name].value = 1.0
    else:
        for n, w in recipe.items():
            keys["GNM • " + n].value = w
    render("avatar", name, (0.00031, 0.055, 1.495), 1, 0.316)
for ob in scene.objects:
    if ob.type == "MESH":
        ob.hide_render = True
with np.load(root / ".work/gnm_openxr_head.npz") as d:
    v = d["template_vertex_positions"]
    faces = d["triangles"]
    basis = d["expression_basis"]
    names = d["expression_names"].tolist()
    weights = {k: w > 0.5 for k, w in zip(d["vertex_group_names"], d["vertex_groups"])}
    faces = faces[~weights["eye_exteriors"][faces].all(axis=1)]


def blender_axes(p):
    return np.column_stack((p[:, 0], -p[:, 2], p[:, 1])).astype(np.float32)


mesh = bpy.data.meshes.new("Reference mesh")
mesh.from_pydata(blender_axes(v).tolist(), [], faces.tolist())
ob = bpy.data.objects.new("GNM v4 OpenXR Head", mesh)
scene.collection.objects.link(ob)
colors = {
    "skin": (0.54, 0.60, 0.68),
    "eyes": (0.81, 0.84, 0.87),
    "irises": (0.07, 0.19, 0.25),
    "pupils": (0.009, 0.012, 0.026),
    "teeth": (0.79, 0.81, 0.82),
    "gums": (0.31, 0.27, 0.3),
    "mouth_sock": (0.095, 0.066, 0.085),
    "tongue": (0.39, 0.26, 0.3),
}
inds = np.zeros(len(faces), np.int32)
for j, (key, color) in enumerate(colors.items()):
    mat = bpy.data.materials.new(key)
    mat.diffuse_color = (*color, 1.0)
    mat.roughness = 0.57
    if mat.node_tree is None:
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.24 if key in ("irises", "pupils") else 0.57
    mesh.materials.append(mat)
    inds[weights[key][faces].sum(1) >= 2] = j
mesh.polygons.foreach_set("material_index", inds)
mesh.polygons.foreach_set("use_smooth", np.ones(len(faces), bool))
mesh.update()
for position, energy, size, colour in [
    ((-0.34, -0.42, 0.67), 6.8, 0.45, (1.0, 0.963, 0.912)),
    ((0.38, -0.25, 0.33), 2.25, 0.39, (0.71, 0.82, 1.0)),
    ((0.24, 0.20, 0.64), 8.0, 0.33, (0.59, 0.78, 1.0)),
]:
    light = bpy.data.lights.new("Softbox", "AREA")
    light.energy = energy * 0.365
    light.shape = "DISK"
    light.size = size
    light.color = colour
    lamp = bpy.data.objects.new("Softbox", light)
    scene.collection.objects.link(lamp)
    look(lamp, position, (0, -0.07, 0.28))
scene.cycles.samples = 7
scene.cycles.use_denoising = True
for name, recipe in poses.items():
    moved = v.copy()
    for key, weight in recipe.items():
        moved += basis[names.index(key)] * weight
    mesh.vertices.foreach_set("co", blender_axes(moved).ravel())
    mesh.update()
    render("gnm", name, (0, -0.074, 0.292), -1, 0.273)
