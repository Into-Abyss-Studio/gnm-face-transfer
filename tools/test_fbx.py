"""Verify a mesh-only FBX round trip. This does not validate the VRChat SDK."""

import json
from pathlib import Path

import bpy
import numpy as np

target = Path.cwd() / ".work/face.fbx"
obj = bpy.data.objects["Face"]
mesh = obj.data


def names(ob):
    return list(ob.data.shape_keys.key_blocks.keys())[1:]


def peaks(ob):
    points = np.empty((len(ob.data.vertices), 3), dtype=np.float32)
    q = points.copy()
    keys = ob.data.shape_keys.key_blocks
    keys[0].data.foreach_get("co", points.ravel())
    values = {}
    for key in list(keys)[1:]:
        key.data.foreach_get("co", q.ravel())
        values[key.name] = float(
            np.linalg.norm((q - points) @ np.array(ob.matrix_world)[:3, :3].T, axis=1).max()
        )
    return values


before = names(obj)
initial = peaks(obj)
assert all(key.value == 0.0 for key in list(mesh.shape_keys.key_blocks)[1:])
assert len(before) == 106
bpy.ops.object.select_all(action="DESELECT")
obj.select_set(True)
bpy.context.view_layer.objects.active = obj
opts = dict(
    filepath=str(target),
    use_selection=True,
    object_types={"MESH"},
    use_mesh_modifiers=False,
    bake_anim=False,
    add_leaf_bones=False,
    path_mode="STRIP",
    use_custom_props=False,
)
assert bpy.ops.export_scene.fbx(**opts) == {"FINISHED"}
bpy.ops.wm.read_factory_settings(use_empty=True)
assert bpy.ops.wm.fbx_import(filepath=str(target), use_anim=False) == {"FINISHED"}
(reloaded,) = [o for o in bpy.context.scene.objects if o.type == "MESH"]
after = names(reloaded)
print("FBX", len(before), len(after), after[41:47])
print("CHANGED", list(set(before) - set(after))[:4])
assert set(before) == set(after)
final = peaks(reloaded)
max_error = max(abs(initial[n] - final[n]) for n in before)
print("PEAK ERROR", max_error)
assert max_error < 2.0e-6
report = {
    "before": len(before),
    "after": len(after),
    "same_names": True,
    "max_peak_error": max_error,
}
Path(".work/fbx.json").write_text(json.dumps(report, indent=2))
print("FBX PASS")
