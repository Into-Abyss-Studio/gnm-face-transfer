"""Report shape integrity on the sample's skin. Run in Blender with the fitted example."""

import json
from pathlib import Path

import bpy
import numpy as np

obj = bpy.data.objects["Face"]
mesh = obj.data
keys = mesh.shape_keys.key_blocks
tri = np.array([p.vertices[:] for p in mesh.polygons if p.material_index == 7])


def coords(key):
    points = np.empty((len(mesh.vertices), 3), np.float32)
    key.data.foreach_get("co", points.ravel())
    return points.astype(float)


def mag(a):
    return np.linalg.norm(a, axis=-1)


def normals(p):
    a, b, c = p[tri].transpose(1, 0, 2)
    return np.cross(b - a, c - a)


def edges(p):
    return mag(p[tri] - p[tri[:, [1, 2, 0]]])


p = coords(keys[0])
n = normals(p)
base_edges = edges(p)
rows = {}
for k in list(keys)[1:]:
    q = coords(k)
    m = normals(q)
    stretch = edges(q) / np.maximum(1e-8, base_edges)
    flip = (n * m).sum(1) < 0
    moved = mag(q - p)
    label = k.name.split(" • ")[-1]
    rows[label] = dict(
        peak_mm=round(float(moved.max() * 1000), 3),
        affected=int(np.sum(moved > 1e-6)),
        reversed_normals=int(np.sum(flip)),
        extreme_edges=int((stretch > 2.5).sum()),
        max_stretch=round(float(stretch.max()), 3),
    )
    if (np.any(flip) or (stretch > 2.5).any()) and (
        label != k.name or "Close" in label or "MTH_A" in label
    ):
        print(label, int(np.sum(flip)), int((stretch > 2.5).sum()), round(float(stretch.max()), 2))
Path(".work/metrics.json").write_text(json.dumps(rows, indent=2), encoding="utf8")
