"""Load both example files and check a clean bake using the installed extension."""

import json
from pathlib import Path

import bpy
import numpy as np

root = Path.cwd()
assert bpy.ops.preferences.addon_enable(module="bl_ext.user_default.gnm_face") == {"FINISHED"}


def open_example(path):
    bpy.ops.wm.open_mainfile(filepath=str(root / path), use_scripts=False)
    obj = bpy.context.object
    assert obj.name == "Face" and obj.select_get()
    assert all(i.packed_file for i in bpy.data.images if i.type == "IMAGE")
    assert not bpy.data.libraries and not any(t.use_module for t in bpy.data.texts)
    assert all(
        space.params.directory == b"//"
        for screen in bpy.data.screens
        for area in screen.areas
        for space in area.spaces
        if space.type == "FILE_BROWSER" and space.params
    )
    assert (
        bpy.data.texts["README.md"].as_string().strip()
        == (root / "GUIDE.md").read_text(encoding="utf8").strip()
    )
    assert obj.gnm_face.method == "AUTO"
    return obj


def snapshot(obj):
    keys = obj.data.shape_keys.key_blocks
    assert all(k.value == 0 for k in list(keys)[1:])
    array = np.asarray([[v.co[:] for v in k.data] for k in keys], dtype=np.float32)
    return list(keys.keys()), array


fitted = open_example("Shino - GNM Face.blend")
labels, reference = snapshot(fitted)
assert len(labels) == 107
if (root / ".work/rendered_keys.npy").is_file():
    assert np.array_equal(reference, np.load(root / ".work/rendered_keys.npy"))
base = open_example("examples/Shino - Base.blend")
old, orig = snapshot(base)
assert len(old) == 42 and labels[:42] == old and np.array_equal(orig, reference[:42])
assert bpy.ops.gnm_face.working_copy() == {"FINISHED"}
trial = bpy.context.object
assert trial != base and trial.data != base.data and trial.hide_render and base.hide_get()
assert trial.gnm_face.method == "AUTO" and trial.gnm_face.slot == -1
assert bpy.ops.gnm_face.check() == {"FINISHED"}
trial.gnm_face.pack = "ONE"
trial.gnm_face.single = "Smile"
assert bpy.ops.gnm_face.bake() == {"FINISHED"}
assert len(trial.data.shape_keys.key_blocks) == 43
assert bpy.ops.gnm_face.preview(key="GNM • Smile") == {"FINISHED"}
assert trial.data.shape_keys.key_blocks["GNM • Smile"].value == 1.0
assert bpy.ops.gnm_face.preview(key="") == {"FINISHED"}
assert trial.data.shape_keys.key_blocks["GNM • Smile"].value == 0.0
trial.gnm_face.pack = "ALL"
assert bpy.ops.gnm_face.bake() == {"FINISHED"}
names, actual = snapshot(trial)
assert names == labels
assert np.array_equal(actual, reference)
original_names, original_coords = snapshot(base)
assert original_names == old and np.array_equal(original_coords, orig)
print("PASS: working copy, Smile, reset and all keys leave the original intact")
base.hide_set(False)
trial.select_set(False)
base.select_set(True)
bpy.context.view_layer.objects.active = base
base.gnm_face.pack = "ALL"
assert bpy.ops.gnm_face.bake() == {"FINISHED"}
names, actual = snapshot(base)
assert names == labels and np.array_equal(actual, reference)
print("PASS: full re-bake reproduces the saved project exactly")
report = dict(
    original_keys=len(old) - 1,
    new_keys=len(names) - len(old),
    vertices=len(base.data.vertices),
    same_coordinates=True,
    images_packed=True,
    neutral=True,
)
(root / ".work/examples.json").write_text(json.dumps(report, indent=2))
