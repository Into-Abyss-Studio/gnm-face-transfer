"""Blender data access. Compute on Basis only. Existing keys stay intact."""

import hashlib
import json
import re

import numpy as np

from . import contact, fit, guard, recipes, transfer

TRACK = "gnm_face_baked_v1"
PREFIX = "GNM • "


def coords_of(collection):
    arr = np.empty(len(collection) * 3, dtype=np.float32)
    collection.foreach_get("co", arr)
    return arr.reshape(-1, 3)


def topology(mesh):
    edges = np.empty(2 * len(mesh.edges), dtype=np.int32)
    mesh.edges.foreach_get("vertices", edges)
    return (
        str(len(mesh.vertices)) + "-" + hashlib.blake2s(edges.tobytes(), digest_size=10).hexdigest()
    )


def pins_of(obj):
    raw = obj.gnm_face.pins
    return json.loads(raw) if raw else {}


def validate(obj):
    if not obj or obj.type != "MESH" or obj.mode != "OBJECT":
        raise fit.FitError("Select a mesh in Object Mode.")
    if obj.data.library or obj.library or not obj.data.is_editable or obj.override_library:
        raise fit.FitError("Use a local, editable mesh.")
    if obj.data.shape_keys and not obj.data.shape_keys.use_relative:
        raise fit.FitError("Absolute shape keys are unsupported. Use a relative-key mesh.")
    if len(obj.data.vertices) < 12 or not len(obj.data.polygons):
        raise fit.FitError("Select a face mesh with polygons.")
    if (
        not np.isfinite(np.array(obj.matrix_world)).all()
        or np.linalg.cond(np.array(obj.matrix_world)[:3, :3]) > 1e6
    ):
        raise fit.FitError("The object transform is singular. Check object scale.")


def geometry(obj):
    validate(obj)
    mesh = obj.data
    keys = mesh.shape_keys
    base = coords_of(keys.reference_key.data if keys else mesh.vertices)
    if not np.isfinite(base).all():
        raise fit.FitError("The Basis contains non-finite coordinates.")
    linear = np.array(obj.matrix_world, dtype=float)[:3, :3]
    # Omit translation to preserve precision in scenes far from the origin.
    world = base @ linear.T
    mesh.calc_loop_triangles()
    triangles = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", triangles)
    mats = np.empty(len(mesh.loop_triangles), dtype=np.int32)
    mesh.loop_triangles.foreach_get("material_index", mats)
    return base, linear, world, triangles.reshape(-1, 3), mats


def mask_for(obj, tris, mats, slot, props):
    mask = np.ones(len(obj.data.vertices), dtype=float)
    if slot >= 0:
        if slot not in mats:
            raise fit.FitError("The selected material has no faces.")
        mask[:] = 0.0
        mask[tris[mats == slot]] = 1.0
        if props.layers:
            for i, mat in enumerate(obj.material_slots):
                name = mat.name.casefold()
                if any(
                    s in name
                    for s in ("brow", "eyeline", "eyelash", "lash", "lid", "facemouth", "eyewhite")
                ):
                    mask[tris[mats == i]] = 1.0
    if props.group:
        group = obj.vertex_groups.get(props.group)
        if group is None:
            raise fit.FitError("Vertex group not found. Choose a mask from this mesh.")
        weights = np.zeros_like(mask)
        for v in obj.data.vertices:
            for g in v.groups:
                if g.group == group.index:
                    weights[v.index] = g.weight
                    break
        mask *= weights
    return mask


def analyze(obj):
    base, linear, world, tris, mats = geometry(obj)
    props = obj.gnm_face
    slot = props.slot
    if props.method == "AUTO":
        result = fit.detect(world, tris, mats, slot, props.front)
        slot = result.material
    else:
        pins = pins_of(obj)
        if pins and props.topology != topology(obj.data):
            raise fit.FitError("Topology changed. Clear the stored landmarks and set them again.")
        points = {k: world[idx].mean(0) for k, idx in pins.items()}
        result = fit.manual(points)
        if slot < 0 and not props.group and len(set(mats)) > 1:
            raise fit.FitError(
                "For a multi-material mesh in Manual mode, pick a skin slot or vertex mask."
            )
    mask = mask_for(obj, tris, mats, slot, props)
    if not np.count_nonzero(mask * transfer.influence(world @ result.rotation, result) > 0):
        raise fit.FitError("The mask does not cover the fitted face.")
    roles = contact.material_roles(obj, tris, mats, slot, world @ result.rotation, result)
    return result, mask, base, linear, world, roles, tris[mats == slot] if slot >= 0 else tris


def find_contacts(obj, base, linear):
    keys = obj.data.shape_keys
    if not keys:
        return {}, {}
    # Avoid matching generated keys and any shape with another relative base.
    candidates = [
        key
        for key in keys.key_blocks
        if key != keys.reference_key
        and key.relative_key == keys.reference_key
        and not key.vertex_group
        and not key.name.startswith(PREFIX)
    ]
    suffixes = {
        "eyes_closed_l": (
            "fcleyeclosel",
            "vrcblinkleft",
            "eyeblinkleft",
            "eyeblinkl",
            "blinkleft",
            "blinkl",
        ),
        "eyes_closed_r": (
            "fcleyecloser",
            "vrcblinkright",
            "eyeblinkright",
            "eyeblinkr",
            "blinkright",
            "blinkr",
        ),
        "jaw_drop": ("jawopen", "fclmtha", "vrcvaa"),
    }

    def clean(s):
        return re.sub("[^a-z0-9]", "", s.casefold())

    def match(names):
        return next(
            (
                k
                for n in names
                for k in candidates
                if clean(k.name) == n or (n.startswith("fcl") and clean(k.name).endswith(n))
            ),
            None,
        )

    result, labels = {}, {}
    for name, aliases in suffixes.items():
        key = match(aliases)
        if key is None and name.startswith("eyes_closed"):
            key = match(("fcleyeclose", "vrcblink", "blink"))
        if key is not None:
            delta = (coords_of(key.data).astype(float) - base) @ linear.T
            if np.isfinite(delta).all() and np.any(delta):
                labels[name] = key.name
                result[name] = delta
    return result, labels


def managed(obj):
    if not obj.data.shape_keys:
        return []
    try:
        names = json.loads(obj.data.get(TRACK, "[]"))
    except (TypeError, ValueError, RecursionError):
        return []
    if not isinstance(names, list):
        return []
    return [
        n
        for n in names
        if isinstance(n, str) and n.startswith(PREFIX) and obj.data.shape_keys.key_blocks.get(n)
    ]


def bake(obj):
    validate(obj)
    if obj.data.users > 1:
        raise fit.FitError("Mesh has multiple users. Make a working copy first.")
    props = obj.gnm_face
    names = fit.source()["names"].tolist()
    ignored = []
    if props.pack == "POSE_JSON":
        recipe, ignored = recipes.parse_pose(props.pose_json, fit.source()["order"].tolist(), names)
        requested = {props.pose_name.strip(): recipe}
    else:
        requested = recipes.recipes(props.pack, props.single, names)
    suffix = (" [" + props.take.strip() + "]") if props.take.strip() else ""
    requested = {name + suffix: recipe for name, recipe in requested.items() if name}
    if not requested or any(
        len((PREFIX + name).encode("utf-8")) > 62 or not name.isprintable() for name in requested
    ):
        raise fit.FitError("Choose a short, printable pose name and take label.")
    mesh = obj.data
    original = mesh.shape_keys
    existing = set(original.key_blocks.keys()) if original else set()
    pending = {n: v for n, v in requested.items() if PREFIX + n not in existing}
    if not pending:
        raise fit.FitError("All requested keys already exist. No keys changed.")
    result, mask, base, linear, world, roles, triangles = analyze(obj)
    config = transfer.Settings(props.strength, props.upper, props.lower, props.depth, props.contact)
    contacts, labels = find_contacts(obj, base, linear) if props.contact else ({}, {})
    idx, shapes, stats = transfer.transfer(world, result, mask, config, pending, contacts, roles)
    prior = managed(obj)
    repair = guard.Guard(world, triangles, idx, mask, result.width) if props.guard else None
    # Prepare before touching the datablock. Keep a rollback list for Blender errors.
    inv = np.linalg.inv(linear).T
    local = {}
    for name, delta in shapes.items():
        if repair:
            delta = repair.repair(delta)
        points = (base[idx] + delta @ inv).astype(np.float32)
        if not np.isfinite(points).all():
            raise fit.FitError("A key contains invalid coordinates.")
        if np.any(points != base[idx]):
            local[PREFIX + name] = points
    if not local:
        raise fit.FitError("No motion with these strengths and mask. No keys changed.")
    added = []
    old_index, old_show = obj.active_shape_key_index, obj.show_only_shape_key
    try:
        if not original:
            added.append(obj.shape_key_add(name="Basis", from_mix=False))
        for name, points in local.items():
            key = obj.shape_key_add(name=name, from_mix=False)
            added.append(key)
            if key.name != name:
                raise fit.FitError("Unexpected key name collision.")
            co = base.copy()
            co[idx] = points
            key.data.foreach_set("co", co.ravel())
            key.relative_key = mesh.shape_keys.reference_key
            key.value = 0.0
        mesh.update()
        mesh[TRACK] = json.dumps(prior + list(local))
    except Exception:
        for key in reversed(added):
            obj.shape_key_remove(key)
        raise
    finally:
        obj.active_shape_key_index = old_index
        obj.show_only_shape_key = old_show
    stats.update(
        added=len(local),
        skipped=len(requested) - len(local),
        labels=labels,
        slot=result.material,
        ignored=ignored,
    )
    return stats
