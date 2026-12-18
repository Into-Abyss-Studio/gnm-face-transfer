"""Surface projection, interpolation and optional contact matching."""

from dataclasses import dataclass

import numpy as np
from mathutils.bvhtree import BVHTree

from . import contact
from .fit import FitError, length, register, smooth, source


def project(vertices, triangles, query):
    """Return triangle indices, barycentric weights and nearest distance."""
    bvh = BVHTree.FromPolygons(vertices.tolist(), triangles.tolist(), all_triangles=True)
    samples = [bvh.find_nearest(x) for x in query.tolist()]
    if any(s[0] is None for s in samples):
        raise FitError("An empty reference surface could not be projected.")
    nearest = np.array([s[0][:] for s in samples])
    ids = triangles[np.array([s[2] for s in samples])]
    a, b, c = vertices[ids].transpose(1, 0, 2)
    edges = np.stack((b - a, c - a), axis=-1)
    uv = (np.linalg.pinv(edges, rcond=1e-7) @ (nearest - a)[:, :, None])[:, :, 0]
    weights = np.clip(np.c_[1 - uv.sum(axis=1), uv], 0, 1)
    weights /= weights.sum(axis=1)[:, None]
    return ids, weights, length(nearest - query)


def rim_map(coords, fit, ref, label):
    """Correspondence across nearly touching lips by arc length on each half."""
    from .fit import halves

    result = []
    for dst, src in zip(
        halves(fit.rings[label], label, fit.invert_mouth),
        halves(ref.rings[label], label, ref.invert_mouth),
    ):
        # Map target samples to their own curve even when the two rims almost touch.
        tree = {tuple(row): i for i, row in enumerate(dst)}
        arc = np.r_[0.0, np.cumsum(length(np.diff(dst, axis=0)))]
        arc /= arc[-1]
        s = np.r_[0.0, np.cumsum(length(np.diff(src, axis=0)))]
        s /= s[-1]
        for row_id, row in enumerate(coords):
            i = tree.get(tuple(row))
            if i is None:
                continue
            t = arc[i]
            j = int(np.clip(np.searchsorted(s, t) - 1, 0, len(s) - 2))
            factor = (t - s[j]) / max(1e-10, s[j + 1] - s[j])
            result.append((row_id, src[j], src[j + 1], factor))
    return result


def correspond(coords, fit):
    data = source()
    reference = data["fit"]
    fitted = register(fit)
    # Translate and normalize before the single-precision BVH query.
    ids, weights, distance = project(
        (fitted - fit.eye) / fit.width, data["triangles"], (coords - fit.eye) / fit.width
    )
    if fit.rings:
        index = {tuple(v): i for i, v in enumerate(data["vertices"])}
        for label in fit.rings:
            for i, a, b, u in rim_map(coords, fit, reference, label):
                ids[i] = (index[tuple(a)], index[tuple(b)], index[tuple(b)])
                weights[i] = (1 - u, u, 0)
                distance[i] = 0.0
    return ids, weights, distance


def influence(coords, fit):
    x, y, z = ((coords - fit.eye) / fit.width).T
    jaw = (fit.pins["chin"][1] - fit.eye[1]) / fit.width
    # Restrict to the front, taper below the jaw and above the brow.
    return (
        smooth(-0.84, -0.25, z)
        * smooth(1.37, 0.91, np.abs(x))
        * smooth(0.88, 0.5, y)
        * smooth(jaw - 0.19, jaw + 0.025, y)
    )


@dataclass
class Settings:
    strength: float = 1.0
    upper: float = 1.0
    lower: float = 1.0
    depth: float = 0.75
    contact: float = 1.0


def scales(name, fit, config):
    ref = source()["fit"]
    sx = fit.width / ref.width
    sy = fit.height / ref.height
    mouth = np.clip(fit.lip_width / ref.lip_width, 0.36 * sy, 1.42 * sx)
    if "brow" in name:
        gain = np.array([sx, 0.55 * sx + 0.45 * sy, sy]) * config.upper
    elif name.startswith(("eyes_", "lid_", "upper_lid")):
        side = name[-1]
        top = "top_" + side
        bottom = "bottom_" + side
        gap = sy
        if top in fit.pins and bottom in fit.pins:
            gap = (fit.pins[top][1] - fit.pins[bottom][1]) / (
                ref.pins[top][1] - ref.pins[bottom][1]
            )
            gap = np.clip(gap, 0.45 * sy, 3.5 * sy)
        gain = (
            np.array([sx, gap if name.startswith("eyes_closed") else 0.5 * (sy + gap), sy])
            * config.upper
        )
    elif name.startswith(("cheek_", "nose_")):
        gain = np.array([sx, sy, sy]) * config.lower
    elif name.startswith("jaw_"):
        chin = (fit.mouth[1] - fit.pins["chin"][1]) / (ref.mouth[1] - ref.pins["chin"][1])
        gain = np.array([0.7 * sy + 0.3 * sx, np.clip(chin, 0.5 * sy, 1.2 * sy), sy]) * config.lower
    else:
        gain = np.array([mouth, 0.45 * sy + 0.55 * mouth, mouth]) * config.lower
    return gain * (1.0, 1.0, config.depth)


def transfer(world, fit, mask, config, recipes, contacts=None, roles=None):
    """Return sparse world-space offsets. A soft vertex mask is applied exactly once.

    contacts, if present, holds existing, Basis-relative world deltas, by control.
    """
    data = source()
    lookup = {str(k): i for i, k in enumerate(data["names"])}
    wanted = list(dict.fromkeys(n for row in recipes.values() for n in row))
    coords = world @ fit.rotation
    envelope = influence(coords, fit)
    candidates = np.flatnonzero((mask > 0) & (envelope > 0))
    if len(candidates) < 12:
        raise FitError("Fewer than 12 vertices in the face region. Check landmarks or mask.")
    points = coords[candidates]
    roles = roles[candidates] if roles is not None else np.zeros(len(points), dtype=np.uint8)
    ids, weights, distance = correspond(points, fit)
    fade = smooth(0.44, 0.15, distance) * envelope[candidates]
    if np.count_nonzero(fade > 0.2) < 12:
        raise FitError("Too few surface matches. Check direction, material and landmarks.")
    # Multiply by the target mask after blending any authored contact shapes.
    values = {}
    used = []
    x, y, _ = ((points - fit.eye) / fit.width).T
    mouth_dist = length((points - fit.mouth) / fit.width * (1.0, 1.25, 0.65))
    for name in wanted:
        offsets = data["deltas"][lookup[name]]
        interp = np.einsum("ijk,ij->ik", offsets[ids], weights)
        delta = interp * scales(name, fit, config) * fade[:, None]
        if name.startswith("eyes_closed"):
            delta = contact.blink(points, delta, roles, fit, name[-1], config)
        if name == "jaw_drop":
            delta = contact.jaw(points, delta, roles, fit, config)
        elif name.startswith("jaw_"):
            delta[roles == contact.LOWER] = delta[length(points - fit.pins["chin"]).argmin()]
            delta[roles == contact.UPPER] = 0.0
        else:
            delta[(roles == contact.UPPER) | (roles == contact.LOWER)] = 0.0
        if contacts and name in contacts and config.contact > 0:
            native = contacts[name][candidates] @ fit.rotation
            if name.startswith("eyes_closed"):
                # Stylized lashes and eye whites may move with the authored lids.
                region = smooth(-0.46, -0.29, y) * smooth(0.51, 0.27, y)
                region *= smooth(-0.05, 0.13, x if name.endswith("_l") else -x)
                native = native * config.upper
            elif name == "jaw_drop":
                # Retain GNM jaw and chin motion outside the lip seal.
                region = smooth(0.52, 0.22, mouth_dist) * 0.85
                native = native * config.lower
            else:
                region = np.zeros_like(fade)
            blend = (region * config.contact * envelope[candidates])[:, None]
            delta += (native - delta) * blend
            used.append(name)
        values[name] = delta
    output = {}
    for name, recipe in recipes.items():
        delta = sum(values[channel] * weight for channel, weight in recipe.items())
        displacement = (delta @ fit.rotation.T) * (mask[candidates] * config.strength)[:, None]
        if not np.isfinite(displacement).all():
            raise FitError("Invalid coordinates. Check mesh transforms and landmarks.")
        output[name] = displacement
    return (
        candidates,
        output,
        dict(
            candidates=len(candidates),
            near=int(np.count_nonzero(distance <= 0.15)),
            p90=float(np.percentile(distance, 90)),
            contacts=used,
        ),
    )
