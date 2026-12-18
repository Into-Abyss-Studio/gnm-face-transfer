"""Integration tests. Run against the installed ZIP with .work/import.blend loaded."""

import hashlib
import importlib
import json
import struct
import zipfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix

extension = "bl_ext.user_default.gnm_face"
assert bpy.ops.preferences.addon_enable(module=extension) == {"FINISHED"}
module = importlib.import_module(extension)
from bl_ext.user_default.gnm_face import bridge, fit  # noqa: E402

with zipfile.ZipFile("gnm_face-0.1.0.zip") as package:
    for name in package.namelist():
        assert (Path(module.__file__).parent / name).read_bytes() == package.read(name)
passed = []


def check(test, condition):
    if not condition:
        raise AssertionError(test)
    print("PASS", test)
    passed.append(test)


def fails(call, text):
    try:
        call()
    except (RuntimeError, ValueError) as exc:
        if text.lower() not in str(exc).lower():
            raise
        return True
    return False


def fingerprint(obj):
    h = hashlib.sha256()
    h.update(bridge.coords_of(obj.data.vertices).tobytes())
    h.update(bridge.topology(obj.data).encode())
    for key in list(obj.data.shape_keys.key_blocks)[:42]:
        h.update(key.name.encode())
        h.update(bridge.coords_of(key.data).tobytes())
        h.update(str((key.value, key.relative_key.name, key.vertex_group)).encode())
    return h.hexdigest()


def activate(obj):
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = obj
    obj.hide_set(False)
    obj.select_set(True)


def native_names(obj):
    with open(".work/shino.glb", "rb") as f:
        n = struct.unpack("<4I", f.read(16))[-1]
        f.read(4)
        d = json.loads(f.read(n))
    for k, n in zip(
        list(obj.data.shape_keys.key_blocks)[1:],
        d["meshes"][0]["primitives"][0]["extras"]["targetNames"],
    ):
        k.name = n


obj = bpy.data.objects["Face"]
activate(obj)
native_names(obj)
obj.active_shape_key_index = 2
obj.data.shape_keys.key_blocks[2].value = 0.37
original = fingerprint(obj)
p = obj.gnm_face
result, mask, base, linear, world, roles, tris = bridge.analyze(obj)
check(
    "Automatic fit finds the correct material and direction",
    result.material == 7 and result.direction == "+Y",
)
check(
    "Material filter protects iris and highlights",
    not mask[
        np.unique(
            [v for f in obj.data.polygons if f.material_index in (5, 6, 8) for v in f.vertices]
        )
    ].any(),
)
check("Fit operator", bpy.ops.gnm_face.check() == {"FINISHED"})
p.pack = "ALL"
check("Bake operator", bpy.ops.gnm_face.bake() == {"FINISHED"})
keys = obj.data.shape_keys.key_blocks
names = bridge.managed(obj)
check(
    "65 new keys with no changes to original keys, values, topology or Basis",
    len(names) == 65 and len(keys) == 107 and original == fingerprint(obj),
)
check("Original active key preserved", obj.active_shape_key_index == 2)
for n in names:
    k = keys[n]
    q = bridge.coords_of(k.data)
    assert (
        np.isfinite(q).all() and np.any(q != base) and k.value == 0 and k.relative_key == keys[0]
    ), n
    assert np.array_equal(q[mask == 0], base[mask == 0]), n
check("Every baked key is finite, moves geometry and respects the material mask", True)
check(
    "Name collisions leave originals alone",
    fails(lambda: bridge.bake(obj), "already exist") and len(keys) == 107,
)
smile = bridge.PREFIX + "Smile"
check(
    "Solo and reset leave other artist sliders alone",
    bpy.ops.gnm_face.preview(key=smile) == {"FINISHED"}
    and keys[smile].value == 1
    and bpy.ops.gnm_face.preview() == {"FINISHED"}
    and keys[smile].value == 0
    and original == fingerprint(obj),
)
for side, sign in [("l", 1), ("r", -1)]:
    off = bridge.coords_of(keys[bridge.PREFIX + "lip_corner_puller_" + side].data) - base
    side_mask = ((world @ result.rotation)[:, 0] - result.eye[0]) * sign > 0
    check(
        "Smile side " + side, np.linalg.norm(off[side_mask]) > 2 * np.linalg.norm(off[~side_mask])
    )
    idx = np.argmin(fit.length(world @ result.rotation - result.pins["corner_" + side]))
    check("Smile lifts corner " + side, (bridge.coords_of(keys[smile].data) - base)[idx, 2] > 0.002)
check(
    "Jaw moves the chin down",
    (bridge.coords_of(keys[bridge.PREFIX + "jaw_drop"].data) - base)[
        np.argmin(fit.length(world @ result.rotation - result.pins["chin"])), 2
    ]
    < -0.01,
)
# JSON input must accept the original model order and reject bad values.
p.pack = "POSE_JSON"
p.pose_json = json.dumps({"jaw_drop": 0.38, "lip_corner_puller_l": 0.7, "tongue_out": 0.2})
p.pose_name = "Mixer"
stats = bridge.bake(obj)
check(
    "Named pose and unsupported channel reporting",
    stats["ignored"] == ["tongue_out"] and stats["added"] == 1,
)
v = np.zeros(68)
order = fit.source()["order"].tolist()
v[order.index("jaw_drop")] = 0.38
v[order.index("lip_corner_puller_l")] = 0.7
p.pose_json = json.dumps(v.tolist())
p.take = "B"
bridge.bake(obj)
check(
    "68-vector and named pose match",
    np.array_equal(
        bridge.coords_of(keys[bridge.PREFIX + "Mixer"].data),
        bridge.coords_of(keys[bridge.PREFIX + "Mixer [B]"].data),
    ),
)
bad = [
    "[]",
    '{"jaw_drop":NaN}',
    '{"jaw_drop":true}',
    '{"jaw_drop":2}',
    '{"unknown":1}',
    '{"jaw_drop":0,"jaw_drop":1}',
    '{"tongue_out":1}',
    "invalid json",
]
for value in bad:
    p.pose_json = value
    assert fails(lambda: bridge.bake(obj), "") and len(keys) == 109
check("Rejected malformed and unsupported poses without writing", True)
p.take = ""
# Confirm that a working copy has independent mesh and Key datablocks.
activate(obj)
check("Working copy command", bpy.ops.gnm_face.working_copy() == {"FINISHED"})
copy = bpy.context.object
check(
    "Working copy is independent and viewport safe",
    copy is not obj
    and copy.data != obj.data
    and copy.data.shape_keys != obj.data.shape_keys
    and copy.hide_render
    and obj.hide_get()
    and not copy.hide_get(),
)
copy.shape_key_clear()
if bridge.TRACK in copy.data:
    del copy.data[bridge.TRACK]
p = copy.gnm_face
p.pack = "ONE"
p.single = "Smile"
p.contact = 0.0
p.guard = False
group = copy.vertex_groups.new(name="TestHalf")
group.add(np.where(base[:, 0] < 0)[0].tolist(), 0.5, "REPLACE")
p.group = group.name
check(
    "Mesh without any shape keys gets a Basis",
    bridge.bake(copy)["added"] == 1 and len(copy.data.shape_keys.key_blocks) == 2,
)
masked = bridge.coords_of(copy.data.shape_keys.key_blocks[1].data) - base
p.group = ""
p.take = "Full"
bridge.bake(copy)
full = bridge.coords_of(copy.data.shape_keys.key_blocks[2].data) - base
check(
    "Zero mask is exact and 50% weight applied once",
    not np.any(masked[base[:, 0] >= 0])
    and np.any(masked)
    and np.max(np.abs(2 * masked[base[:, 0] < 0] - full[base[:, 0] < 0])) < 2e-7,
)
copy.rotation_mode = "XYZ"
copy.scale = (0.7, 1.3, 0.83)
copy.rotation_euler.z = np.pi
copy.location = (15, 5, -3)
bpy.context.view_layer.update()
p.take = "Transform"
check(
    "Transform-aware auto fit under nonuniform scale",
    bridge.analyze(copy)[0].direction == "-Y" and bridge.bake(copy)["added"] == 1,
)
copy.matrix_world = Matrix.Identity(4)
bpy.context.view_layer.update()
# Store picks via the real Edit Mode operator.
p.slot = 7
p.method = "MANUAL"
p.take = "Manual"
check("Missing manual points fail without changes", fails(lambda: bridge.bake(copy), "eye center"))
bpy.ops.object.mode_set(mode="EDIT")
for key, point in result.pins.items():
    if key not in fit.LABELS:
        continue
    points = world @ result.rotation
    target = point
    ids = [int(np.argmin(fit.length(points - target)))]
    if key.startswith("eye_"):
        ids = [
            int(np.argmin(fit.length(points - result.pins[tag + key[-1]])))
            for tag in ["top_", "bottom_"]
        ]
    bpy.ops.mesh.select_all(action="DESELECT")
    bm = bmesh.from_edit_mesh(copy.data)
    bm.verts.ensure_lookup_table()
    for i in ids:
        bm.verts[i].select_set(True)
    bmesh.update_edit_mesh(copy.data, loop_triangles=False, destructive=False)
    assert bpy.ops.gnm_face.set_pin(pin=key) == {"FINISHED"}
bpy.ops.object.mode_set(mode="OBJECT")
check(
    "Edit mode landmarks and manual bake",
    len(bridge.pins_of(copy)) == 12 and bridge.bake(copy)["added"] == 1,
)
p.topology = "stale"
p.take = "Stale"
check("Stale landmark detection", fails(lambda: bridge.bake(copy), "Topology changed"))
check("Pin reset", bpy.ops.gnm_face.clear_pins() == {"FINISHED"} and not bridge.pins_of(copy))
p.method = "AUTO"
p.slot = -1
shared = copy.copy()
bpy.context.scene.collection.objects.link(shared)
check("Multi-user mesh blocked", fails(lambda: bridge.bake(copy), "multiple users"))
bpy.data.objects.remove(shared, do_unlink=True)
copy.data.shape_keys.use_relative = False
check("Absolute keys blocked", fails(lambda: bridge.bake(copy), "Absolute"))
copy.data.shape_keys.use_relative = True
check("Original still untouched after working-copy edits", original == fingerprint(obj))
check(
    "Unregister",
    bpy.ops.preferences.addon_disable(module=extension) == {"FINISHED"}
    and not hasattr(bpy.types.Object, "gnm_face"),
)
check("Re-enable", bpy.ops.preferences.addon_enable(module=extension) == {"FINISHED"})
Path(".work/tests.json").write_text(json.dumps(passed, indent=2))
print("TOTAL PASSED", len(passed))
