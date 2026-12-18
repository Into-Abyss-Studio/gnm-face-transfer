"""Small local corrections for folded or extremely stretched skin triangles.

Uses a rest-normal projected area constraint. This tests local orientation,
not intersections, and deliberately excludes detached cards and teeth.
"""

import numpy as np

from .fit import length


class Guard:
    def __init__(self, points, triangles, candidates, mask, width):
        # Share correction vectors between co-located UV splits with matching
        # mask weights, without silently moving any protected vertex.
        index = np.full(len(points), -1, dtype=np.int32)
        index[candidates] = np.arange(len(candidates))
        faces = index[triangles]
        faces = faces[(faces >= 0).all(1)]
        local = (points[candidates] - points[candidates].mean(0)) / width
        token = np.c_[np.round(local, 7), mask[candidates]]
        _, representative, joined = np.unique(token, axis=0, return_inverse=True, return_index=True)
        self.joined = joined.ravel()
        face_vertices = np.unique(faces)
        representative[self.joined[face_vertices]] = face_vertices
        self.first = representative
        self.width = width
        self.base = local[representative]
        faces = self.joined[faces]
        a, b, c = self.base[faces].transpose(1, 0, 2)
        normal = np.cross(b - a, c - a)
        size = length(normal)
        valid = size > 1e-11
        self.tri = faces[valid]
        self.area = size[valid]
        self.axis = normal[valid] / self.area[:, None]
        self.edges = np.unique(
            np.sort(
                np.concatenate((self.tri[:, [0, 1]], self.tri[:, [1, 2]], self.tri[:, [2, 0]])),
                axis=1,
            ),
            axis=0,
        )
        i, j = self.edges.T
        self.limit = np.maximum(2.35 * length(self.base[i] - self.base[j]), 0.0012)

    def repair(self, delta, steps=96):
        if not len(self.tri):
            return delta
        initial = self.base + delta[self.first] / self.width
        p = initial.copy()
        i, j = self.edges.T
        for _ in range(steps):
            a, b, c = p[self.tri].transpose(1, 0, 2)
            area = np.einsum("ij,ij->i", np.cross(b - a, c - a), self.axis)
            folded = area < self.area * 0.08
            span = length(p[i] - p[j])
            long = span > self.limit
            if not folded.any() and not long.any():
                break
            moves = np.zeros_like(p)
            count = np.zeros(len(p))
            if folded.any():
                ids = self.tri[folded]
                verts = p[ids]
                grad = np.cross(
                    verts[:, [1, 2, 0]] - verts[:, [2, 0, 1]], self.axis[folded, None, :]
                )
                norm = (grad * grad).sum((1, 2))
                coeff = (0.13 * self.area[folded] - area[folded]) / np.maximum(norm, 1e-18)
                np.add.at(moves, ids, grad * coeff[:, None, None])
                np.add.at(count, ids, 1.0)
            if long.any():
                u, v = i[long], j[long]
                shift = 0.5 * (p[v] - p[u]) * (1.0 - 0.98 * self.limit[long] / span[long])[:, None]
                np.add.at(moves, u, shift)
                np.add.at(moves, v, -shift)
                np.add.at(count, u, 1.0)
                np.add.at(count, v, 1.0)
            p += moves / np.maximum(count, 1.0)[:, None]
        return delta + ((p - initial) * self.width)[self.joined]
