"""Generate a packed Blender example and render actual transferred poses in Cycles.
Run from the workspace root with Blender in factory background mode.
"""

import hashlib
import json
import struct
import sys
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))
import gnm_face  # noqa: E402
from gnm_face import bridge  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
save = "save" in argv
src = ROOT / ".work/shino.glb"
if (
    hashlib.sha256(src.read_bytes()).hexdigest()
    != "1e177c1a7b14f783a9c48395831db8616260d3bddd4154cb2784b779adca49b5"
):
    raise ValueError("Expected the CC0 beta Sendagaya Shino VRM")
with src.open("rb") as f:
    size = struct.unpack("<4I", f.read(16))[-1]
    f.read(4)
    doc = json.loads(f.read(size))
assert doc["extensions"]["VRM"]["meta"]["licenseName"] == "CC0"
# Blender reads mesh-level target names. This VRM stores them on each primitive.
bpy.ops.wm.read_factory_settings(use_empty=True)
gnm_face.register()
bpy.ops.import_scene.gltf(filepath=str(src), import_pack_images=True)
scene = bpy.context.scene
for ob in list(scene.objects):
    if ob.type == "MESH" and ob.name not in ("Face", "Body", "Hair001"):
        bpy.data.objects.remove(ob, do_unlink=True)
obj = bpy.data.objects["Face"]
names = doc["meshes"][0]["primitives"][0]["extras"]["targetNames"]
keys = obj.data.shape_keys.key_blocks
assert len(names) + 1 == len(keys)
for key, name in zip(list(keys)[1:], names):
    key.name = name
bpy.ops.object.select_all(action="DESELECT")
bpy.context.view_layer.objects.active = obj
obj.select_set(True)
props = obj.gnm_face
if "fixture" in argv:
    bpy.context.preferences.filepaths.file_preview_type = "NONE"
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / ".work/import.blend"), compress=True)
props.pack = "ALL"
props.contact = 0.0 if "pure" in argv else 1.0
print("FIT", bpy.ops.gnm_face.check(), props.info)
print("TRANSFER", bpy.ops.gnm_face.bake(), props.info)
assert len(keys) == len(names) + 66
props.pack = "POSES"
props.filter_keys = ""
# Isolate the rig visually without changing its binding.
for ob in scene.objects:
    if ob.type == "ARMATURE" or ob.type == "EMPTY":
        ob.hide_set(True)
# Set up an orthographic portrait of the actual mesh.
scene.render.engine = "CYCLES"
scene.cycles.samples = 5
scene.cycles.use_denoising = False
scene.cycles.transparent_max_bounces = 24
scene.cycles.max_bounces = 2
scene.cycles.device = "CPU"
scene.render.resolution_x = 512
scene.render.resolution_y = 512
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.view_settings.view_transform = "Standard"
scene.world = bpy.data.worlds.new("Portrait background")
scene.world.color = (0.022, 0.035, 0.058)
if scene.world.node_tree:
    scene.world.node_tree.nodes.get("Background").inputs[0].default_value = (
        0.022,
        0.035,
        0.058,
        1.0,
    )
for mat in bpy.data.materials:
    if mat.node_tree:
        tex = next((n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE"), None)
        if tex:
            mat.node_tree.nodes.active = tex
camera = bpy.data.cameras.new("Expression review")
camera.type = "ORTHO"
camera.ortho_scale = 0.335
cam = bpy.data.objects.new("Expression review", camera)
scene.collection.objects.link(cam)
scene.camera = cam
focus = Vector((0.00031, 0.045, 1.496))
cam.location = focus + Vector((0, 1, 0))
cam.rotation_euler = (focus - cam.location).to_track_quat("-Z", "Y").to_euler()
camera.clip_start = 0.01
scene.render.filepath = "//GNM-preview.png"
scene.render.use_file_extension = True
bpy.context.view_layer.update()
for screen in bpy.data.screens:
    if screen.name != "Layout":
        continue
    for area in screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.region_3d.view_location = focus
            space.region_3d.view_rotation = cam.rotation_euler.to_quaternion()
            space.region_3d.view_distance = 0.374
            space.region_3d.view_perspective = "ORTHO"
            space.shading.type = "SOLID"
            space.shading.light = "FLAT"
            space.shading.color_type = "TEXTURE"
            space.shading.show_object_outline = False
            space.shading.type = "MATERIAL"
            space.shading.use_scene_world = True
            space.shading.use_scene_lights = True
            space.overlay.show_overlays = False
            space.show_region_ui = True
            space.clip_start = 0.002
        elif area.type == "PROPERTIES":
            area.spaces.active.context = "DATA"
obj.active_shape_key_index = len(names) + 1
if save:
    # The Shading workspace can retain the local user's Documents path.
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "FILE_BROWSER" and space.params:
                    space.params.directory = b"/" * len(space.params.directory)
                    space.params.directory = b"//"
    for path in ["GUIDE.md", "gnm_face/NOTICE.txt", "gnm_face/Apache-2.0.txt"]:
        if Path(path).exists():
            txt = bpy.data.texts.new("README.md" if path == "GUIDE.md" else Path(path).name)
            txt.write(Path(path).read_text(encoding="utf8"))
    bpy.ops.file.pack_all()
    bpy.context.preferences.filepaths.file_preview_type = "NONE"
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "Shino - GNM Face.blend"), compress=True)
out = ROOT / (".work/pure" if "pure" in argv else ".work/renders")
out.mkdir(exist_ok=True)
for name in argv:
    if name in ("save", "pure", "fixture"):
        continue
    bpy.ops.gnm_face.preview(key="" if name == "Neutral" else bridge.PREFIX + name.split("+")[0])
    if "+" in name:
        for part in name.split("+")[1:]:
            label, value = part.split("=")
            keys[bridge.PREFIX + label].value = float(value)
    scene.render.filepath = str(out / (name.replace(" ", "_") + ".png"))
    bpy.ops.render.render(write_still=True)
if save:
    # Save a separate, ready-to-bake practice file. Only remove keys we
    # generated in this batch, from the transient scene after saving the demo.
    for key_name in reversed(bridge.managed(obj)):
        obj.shape_key_remove(obj.data.shape_keys.key_blocks[key_name])
    del obj.data[bridge.TRACK]
    obj.active_shape_key_index = 0
    props.info = ""
    assert len(obj.data.shape_keys.key_blocks) == 42
    (ROOT / "examples").mkdir(exist_ok=True)
    scene.render.filepath = "//GNM-preview.png"
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "examples/Shino - Base.blend"), compress=True)
gnm_face.unregister()
# Release temporary UI regions created by show_region_ui during a batch build.
if bpy.app.background:
    bpy.ops.wm.read_factory_settings(use_empty=True)
