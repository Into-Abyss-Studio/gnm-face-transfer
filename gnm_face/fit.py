"""Landmark detection and non-rigid registration. Coordinates are row vectors.

Canonical +X is the character's left, +Y is up and +Z points out of the face.
No Blender dependencies in this module.
"""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np


class FitError(ValueError):
    pass


LABELS = {
    "eye_r": "Right eye center",
    "eye_l": "Left eye center",
    "corner_r": "Right mouth corner",
    "corner_l": "Left mouth corner",
    "nose": "Nose tip",
    "chin": "Bottom of chin",
    "upper": "Upper lip seam",
    "lower": "Lower lip seam",
    "top_r": "Right upper lid",
    "bottom_r": "Right lower lid",
    "top_l": "Left upper lid",
    "bottom_l": "Left lower lid",
}
REQUIRED = tuple(LABELS)[:6]
FRONTS = {"-Y": (0, -1, 0), "+Y": (0, 1, 0), "-X": (-1, 0, 0), "+X": (1, 0, 0)}


def length(x):
    return np.linalg.norm(x, axis=-1)


def unit(x):
    size = length(x)
    if not np.isfinite(size) or size < 1e-10:
        raise FitError("Landmarks overlap. Check eyes and chin.")
    return x / size


def smooth(a, b, v):
    t = np.clip((v - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def boundaries(vertices, faces):
    """Ordered boundary cycles. Join split UV vertices only for detection."""
    if len(faces) == 0:
        return []
    ids, mapped = np.unique(faces.ravel(), return_inverse=True)
    pos = vertices[ids]
    step = max(float(np.ptp(pos, axis=0).max()) * 1e-7, 1e-12)
    _, first, weld = np.unique(
        np.rint((pos - pos.min(0)) / step).astype(np.int64),
        axis=0,
        return_index=True,
        return_inverse=True,
    )
    tri = ids[first[weld[mapped]]].reshape(-1, 3)
    edges = np.sort(np.concatenate([tri[:, (0, 1)], tri[:, (1, 2)], tri[:, (2, 0)]]), axis=1)
    edges, counts = np.unique(edges, axis=0, return_counts=True)
    graph = {}
    for a, b in edges[counts == 1].tolist():
        graph.setdefault(a, []).append(b)
        graph.setdefault(b, []).append(a)
    rings = []
    seen = set()
    for start in graph:
        if start in seen:
            continue
        path = []
        cur = start
        while cur not in seen and len(graph[cur]) == 2:
            seen.add(cur)
            path.append(cur)
            a, b = graph[cur]
            cur = b if len(path) > 1 and a == path[-2] else a
        if cur == start and len(path) >= 6:
            rings.append(np.asarray(path))
    return rings


def split_ring(points):
    """Match upper and lower curves independently, including near-closed lips."""
    points = np.roll(points, -int(points[:, 0].argmin()), axis=0)
    right = int(points[:, 0].argmax())
    a = points[: right + 1]
    b = np.concatenate((points[right:], points[:1]))[::-1]
    if len(a) < 3 or len(b) < 3:
        raise FitError(
            "A detected opening has no distinct upper and lower curves. Use manual landmarks."
        )
    return (a, b) if a[1:-1, 1].mean() > b[1:-1, 1].mean() else (b, a)


def sample(curve, t):
    arc = np.r_[0.0, np.cumsum(length(np.diff(curve, axis=0)))]
    if arc[-1] < 1e-10:
        raise FitError("An opening has zero width.")
    return np.stack([np.interp(t, arc / arc[-1], a) for a in curve.T], axis=-1)


def halves(points, label, invert_mouth):
    curves = split_ring(points)
    return curves[::-1] if label == "mouth" and invert_mouth else curves


def ring_pins(rings, invert_mouth=False):
    pins = {}
    for label, points in rings.items():
        a, b = halves(points, label, invert_mouth)
        high = sample(a, 0.5)
        low = sample(b, 0.5)
        if label == "mouth":
            pins.update(corner_r=a[0], corner_l=a[-1], upper=high, lower=low)
        else:
            pins["eye_" + label] = (high + low) * 0.5
            pins["top_" + label] = high
            pins["bottom_" + label] = low
    return pins


@dataclass
class Fit:
    pins: dict
    rotation: np.ndarray
    rings: dict
    material: int = -1
    direction: str = "Manual"
    invert_mouth: bool = False

    @property
    def width(self):
        return length(self.pins["eye_l"] - self.pins["eye_r"])

    @property
    def mouth(self):
        return (self.pins["corner_r"] + self.pins["corner_l"]) * 0.5

    @property
    def eye(self):
        return (self.pins["eye_r"] + self.pins["eye_l"]) * 0.5

    @property
    def lip_width(self):
        return length(self.pins["corner_l"] - self.pins["corner_r"])

    @property
    def height(self):
        return self.eye[1] - self.mouth[1]

    def check(self):
        if self.width < 1e-9 or not 0.23 < self.height / self.width < 2.2:
            raise FitError("Check the distance from the eyes to the mouth.")
        w = self.width
        if (
            not 0.10 < self.lip_width / w < 1.65
            or self.pins["corner_l"][0] <= self.pins["corner_r"][0]
        ):
            raise FitError("Check both mouth corners and the character’s left and right.")
        if self.pins["chin"][1] >= self.mouth[1] - 0.04 * w:
            raise FitError("The chin must be below the mouth.")
        if self.pins["nose"][2] < self.eye[2] - 0.04 * w:
            raise FitError(
                "The nose points away. Check left and right from the character’s perspective."
            )
        if not self.mouth[1] - 0.1 * w < self.pins["nose"][1] < self.eye[1] + 0.2 * w:
            raise FitError("Place the nose tip between the eyes and mouth.")
        for a, b in [("upper", "lower"), ("top_l", "bottom_l"), ("top_r", "bottom_r")]:
            if a in self.pins and b in self.pins and self.pins[a][1] < self.pins[b][1] - 0.01 * w:
                raise FitError("Check upper and lower landmark order.")
        return self


def manual(points):
    missing = [LABELS[k] for k in REQUIRED if k not in points]
    if missing:
        raise FitError("Set " + ", ".join(missing) + " in Edit Mode.")
    left = unit(points["eye_l"] - points["eye_r"])
    up = (points["eye_l"] + points["eye_r"]) * 0.5 - points["chin"]
    front = unit(np.cross(left, up))
    rot = np.stack([left, np.cross(front, left), front], axis=1)
    return Fit({k: p @ rot for k, p in points.items()}, rot, {}).check()


def detect(vertices, triangles, materials, material=-1, direction="AUTO"):
    """Search each material for two eye apertures above a central lip aperture."""
    best = None
    score_best = np.inf
    for slot in np.unique(materials) if material < 0 else [material]:
        faces = triangles[materials == slot]
        if len(faces) < 32:
            continue
        cycles = boundaries(vertices, faces)
        if len(cycles) < 3:
            continue
        ids = np.unique(faces)
        for name in FRONTS if direction == "AUTO" else [direction]:
            front = FRONTS[name]
            up = (0, 0, 1)
            rot = np.stack([np.cross(up, front), up, front], axis=1).astype(float)
            coords = vertices @ rot
            openings = []
            for ring in cycles:
                p = coords[ring]
                w, h, d = np.ptp(p, axis=0)
                if w > 1e-10 and h < 1.4 * w and d < 1.25 * w:
                    openings.append((w, h, (p.max(0) + p.min(0)) * 0.5, p))
            # Cap candidate search on heavily fragmented accessories.
            openings = sorted(openings, key=lambda o: -o[0])[:48]
            for w, h, c, right_ring in openings:
                if h < 0.065 * w:
                    continue
                for ww, hh, cc, left_ring in openings:
                    span = cc[0] - c[0]
                    if not 0.15 * span < w < 0.88 * span or not 0.62 * w < ww < 1.6 * w:
                        continue
                    if abs(c[1] - cc[1]) > 0.13 * span or abs(c[2] - cc[2]) > 0.18 * span:
                        continue
                    eye = (c + cc) * 0.5
                    for mw, mh, mc, m in openings:
                        dist = (eye[1] - mc[1]) / span
                        if not 0.31 < dist < 1.95 or not 0.13 < mw / span < 1.35 or mh > 0.8 * mw:
                            continue
                        if (
                            abs(eye[0] - mc[0]) > 0.19 * span
                            or not -0.04 < (mc[2] - eye[2]) / span < 0.82
                        ):
                            continue
                        score = (
                            (
                                abs(w - ww)
                                + abs(h - hh)
                                + abs(c[2] - cc[2])
                                + abs(c[1] - cc[1])
                                + 2 * abs(eye[0] - mc[0])
                                + mh * 0.32
                            )
                            / span
                            + 0.12 * abs(dist - 0.92)
                            + 0.08 * abs(w / span - 0.42)
                        )
                        if score >= score_best:
                            continue
                        central = coords[ids]
                        central = central[np.abs(central[:, 0] - eye[0]) < 0.16 * span]
                        nasal = central[
                            (central[:, 1] > mc[1] + 0.09 * span) & (central[:, 1] < eye[1])
                        ]
                        chin = central[
                            (central[:, 1] < mc[1] - 0.055 * span)
                            & (central[:, 1] > mc[1] - 0.98 * span)
                            & (central[:, 2] > eye[2] - 0.16 * span)
                        ]
                        if not len(chin) or not len(nasal):
                            continue
                        nose_tip = nasal[nasal[:, 2].argmax()]
                        if nose_tip[2] < eye[2] + 0.02 * span or nose_tip[2] < mc[2] - 0.03 * span:
                            continue
                        rings = {"r": right_ring, "l": left_ring, "mouth": m}
                        try:
                            pins = ring_pins(rings)
                            pins.update(nose=nose_tip, chin=chin[chin[:, 1].argmin()])
                            fit = Fit(pins, rot, rings, int(slot), name).check()
                        except FitError:
                            continue
                        score_best, best = score, fit
    if best is None:
        raise FitError(
            "Could not find two eye openings and a mouth on one material. Set six manual landmarks."
        )
    return best


@lru_cache(maxsize=1)
def source():
    with np.load(Path(__file__).with_name("surface.npz"), allow_pickle=False) as f:
        src = {k: f[k] for k in ("vertices", "triangles", "names", "deltas", "landmarks", "order")}
    xyz = src["vertices"].astype(float)
    loops = boundaries(xyz, src["triangles"])
    lm = src["landmarks"].astype(float)
    rings = {
        key: xyz[min(loops, key=lambda r: length(xyz[r].mean(0) - lm[i]))]
        for key, i in (("mouth", 62), ("r", 37), ("l", 43))
    }
    # At the inner edge of the v4 skin the lower lip actually sits above
    # the upper lip. Identify it by jaw motion instead of vertical position.
    jaw = src["deltas"][list(src["names"]).index("jaw_drop")]
    lookup = {tuple(v): i for i, v in enumerate(xyz)}
    amounts = [
        jaw[[lookup[tuple(p)] for p in curve], 1].mean() for curve in split_ring(rings["mouth"])
    ]
    invert = bool(amounts[0] < amounts[1])
    pins = ring_pins(rings, invert)
    pins.update(nose=lm[30], chin=lm[8])
    src["fit"] = Fit(pins, np.eye(3), rings, invert_mouth=invert)
    return src


def register(fit):
    """Fit the neutral reference by RBF interpolation, keeping outer support fixed."""
    src = source()
    ref = src["fit"]
    base = src["vertices"].astype(float)
    scale = np.array(
        [
            fit.width / ref.width,
            fit.height / ref.height,
            0.5 * (fit.width / ref.width + fit.height / ref.height),
        ]
    )
    a, b = [], []
    for key in ("nose", "chin"):
        a.append(ref.pins[key])
        b.append(fit.pins[key])
    if fit.rings:
        for key in fit.rings:
            src_halves = halves(ref.rings[key], key, ref.invert_mouth)
            dst_halves = halves(fit.rings[key], key, fit.invert_mouth)
            for j, (s, t) in enumerate(zip(src_halves, dst_halves)):
                u = np.linspace(0.0, 1.0, 9)
                if j:
                    u = u[1:-1]
                a.extend(sample(s, u))
                b.extend(sample(t, u))
    else:
        for key in fit.pins:
            if key in ("nose", "chin"):
                continue
            if (
                key in ("eye_r", "eye_l")
                and "top_" + key[-1] in fit.pins
                and "bottom_" + key[-1] in fit.pins
            ):
                continue
            a.append(ref.pins[key])
            b.append(fit.pins[key])
    # Neutral outer anchors keep the fit stable far from the eye and lip curves.
    for offset in [
        (-1.12, 0, -0.85),
        (1.12, 0, -0.85),
        (0, 0.88, -0.28),
        (0, 0.1, -2.3),
        (-0.87, -1.1, -0.85),
        (0.87, -1.1, -0.85),
        (0, -2, -1.55),
    ]:
        a.append(ref.eye + ref.width * np.array(offset))
        b.append(fit.eye + ref.width * np.array(offset) * scale)
    centers = (np.array(a) - ref.eye) / ref.width
    targets = (np.array(b) - fit.eye) / fit.width
    n = len(centers)
    p = np.c_[np.ones(n), centers]
    # -r with an affine tail is a 3D biharmonic spline.
    kernel = -length(centers[:, None] - centers[None, :]) + 0.003 * np.eye(n)
    system = np.block([[kernel, p], [p.T, np.zeros((4, 4))]])
    params = np.linalg.solve(system, np.vstack((targets, np.zeros((4, 3)))))
    fitted = []
    for chunk in np.array_split((base - ref.eye) / ref.width, 6):
        fitted.append(
            np.c_[-length(chunk[:, None] - centers[None, :]), np.ones(len(chunk)), chunk] @ params
        )
    return np.vstack(fitted) * fit.width + fit.eye
