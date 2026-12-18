"""Contour constraints for non-human proportions and detached accessory layers."""

import numpy as np

from .fit import halves, length, smooth, source

SKIN, LASH, WHITE, BROW, SOCKET, UPPER, LOWER = range(7)


def material_roles(obj, faces, mats, slot, coords, fit):
    """Classify only recognized extra layers. Never expand a user's weight mask."""
    roles = np.zeros(len(coords), dtype=np.uint8)
    for i, mat in enumerate(obj.material_slots):
        name = mat.name.lower()
        if i == slot:
            continue
        match = faces[mats == i]
        if not len(match):
            continue
        ids = np.unique(match)
        if "brow" in name:
            roles[ids] = BROW
        elif "eyewhite" in name:
            roles[ids] = WHITE
        elif "lash" in name or "eyeline" in name:
            roles[ids] = LASH
        elif "facemouth" in name or any(k in name for k in ("teeth", "tooth", "tongue")):
            # Distinguish the mouth cavity (shares the rim) from separate
            # islands. Move the latter rigidly with the jaw or upper teeth.
            step = fit.width * 1e-5
            xyz = np.rint((coords - fit.mouth) / step).astype(np.int64)
            skin = (mats == slot) if slot >= 0 else (mats != i)
            seam = {tuple(row) for row in xyz[np.unique(faces[skin])]}
            lookup = {}
            graph = {}
            for idx in ids:
                token = tuple(xyz[idx])
                j = lookup.setdefault(token, idx)
                graph.setdefault(j, set()).add(idx)
                graph.setdefault(idx, set()).add(j)
            for a, b, c in match:
                graph[a].update((b, c))
                graph[b].update((a, c))
                graph[c].update((b, a))
            done = set()
            for idx in ids:
                if idx in done:
                    continue
                group = set()
                stack = [idx]
                while stack:
                    j = stack.pop()
                    if j not in group:
                        group.add(j)
                        stack.extend(graph[j] - group)
                done.update(group)
                island = list(group)
                if any(tuple(xyz[j]) in seam for j in island):
                    roles[island] = SOCKET
                else:
                    center = coords[island].mean(0)
                    roles[island] = (
                        LOWER
                        if (
                            "tongue" in name
                            or "lower" in name
                            or center[1] < fit.mouth[1] + 0.036 * fit.width
                        )
                        else UPPER
                    )
    if slot >= 0:
        roles[np.unique(faces[mats == slot])] = SKIN
    return roles


def blink(points, delta, roles, fit, side, config):
    """Match the GNM closing ratio to the target aperture and carry layered lashes."""
    if not fit.rings:
        return delta
    data = source()
    ref = data["fit"]
    a, b = halves(ref.rings[side], side, False)
    i = data["names"].tolist().index("eyes_closed_" + side)
    tips = [p[len(p) // 2] for p in (a, b)]
    match = [np.argmin(length(data["vertices"] - p)) for p in tips]
    amount = data["deltas"][i, match, 1]
    closure = np.clip((amount[1] - amount[0]) / (tips[0][1] - tips[1][1]), 0.5, 1.0)
    bias = np.clip(-amount[0] / max(amount[1] - amount[0], 1e-6), 0.6, 0.88)
    upper, lower = halves(fit.rings[side], side, False)
    x, y, z = points.T

    def at_x(curve, k):
        s = curve[:, 0].argsort()
        return np.interp(x, curve[s, 0], curve[s, k])

    top = at_x(upper, 1)
    bot = at_x(lower, 1)
    start = upper[0, 0]
    end = upper[-1, 0]
    w = end - start
    gap = np.max(upper[:, 1]) - np.min(lower[:, 1])
    if gap < 0.03 * w:
        return delta
    # Use a smooth common seam rather than pulling nearby surfaces through each other.
    t = np.clip((x - start) / w, 0, 1)
    line = upper[0, 1] * (1 - t) + upper[-1, 1] * t
    closed = line - 4 * t * (1 - t) * gap * (bias - 0.5) * closure
    band = np.maximum(0, np.maximum(y - top, bot - y))
    blend = smooth(0.38 * w, 0, np.maximum(start - x, x - end)) * smooth(
        0.85 * gap, 0.25 * gap, band
    )
    ztop = at_x(upper, 2)
    zbot = at_x(lower, 2)
    zseam = np.maximum(ztop, zbot) + 0.08 * gap
    blend *= smooth(0.62 * w, 0.22 * w, np.abs(z - zseam))
    blend[roles == BROW] = 0.0
    target = delta.copy()
    fraction = np.clip((y - bot) / np.maximum(top - bot, 1e-8), 0, 1)
    y_anchor = bot + (top - bot) * fraction
    target[:, 0] *= 0.08
    target[:, 1] = (closed - y_anchor) * config.upper
    target[:, 2] = (zseam - (zbot + (ztop - zbot) * fraction)) * config.upper * config.depth
    # Eye-white cards continue behind the seam. The lash texture is kept compact.
    lash = roles == LASH
    white = roles == WHITE
    target[lash, 1] -= (y[lash] - y_anchor[lash]) * 0.52 * config.upper
    target[white, 2] -= (
        0.32 * gap * smooth(0.07 * gap, 0.27 * gap, np.abs(y[white] - closed[white])) * config.upper
    )
    if np.any(lash):
        blend[lash] = smooth(
            0.38 * w, 0.04 * w, np.maximum(start - x[lash], x[lash] - end)
        ) * smooth(gap, 0.58 * gap, band[lash])
    return delta + (target - delta) * blend[:, None]


def jaw(points, delta, roles, fit, config):
    """Scale jaw travel by the lip span on small mouths and keep teeth rigid."""
    size = fit.lip_width
    tiny = smooth(0.67, 0.27, size / fit.width)
    dist = length((points - fit.mouth) * (1.0, 1.25, 0.7))
    area = smooth(0.55 * fit.width, min(0.5 * size, 0.36 * fit.width), dist) * tiny
    # Preserve a little of the aperture above the corners on stylized heads.
    shift = 0.29 * size * config.lower
    delta[:, 1] += area * shift
    delta[:, 2] *= 1.0 - 0.26 * area
    anchor_low = fit.pins.get("lower", fit.mouth)
    anchor_high = fit.pins.get("upper", fit.mouth)

    def at(p):
        d = length(points - p)
        return delta[d.argmin()].copy()

    low = at(anchor_low)
    high = at(anchor_high)
    lower = roles == LOWER
    upper = roles == UPPER
    # Fall back to GNM chin travel if opposing contact anchors were not provided.
    if low[1] >= high[1] - 0.03 * fit.width * config.lower:
        low = at(fit.pins["chin"])
        high = np.zeros(3)
    delta[lower] = low
    delta[upper] = high
    if np.any(lower):
        delta[lower, 2] -= 0.14 * size * config.depth * config.lower
    if np.any(upper):
        delta[upper, 2] -= 0.1 * size * config.depth * config.lower
    sock = roles == SOCKET
    if np.any(sock):
        p = points[sock]
        top = smooth(-0.15 * size, 0.32 * size, p[:, 1] - fit.mouth[1])
        inside = smooth(0.03 * size, 0.36 * size, fit.mouth[2] - p[:, 2])
        goal = low + (high - low) * top[:, None]
        delta[sock] += (goal - delta[sock]) * inside[:, None]
    return delta
