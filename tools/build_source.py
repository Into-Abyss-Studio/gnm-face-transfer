"""Regenerate the compact, offline surface using Google's official NumPy backend."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / ".work/GNM"
WEIGHTS = ROOT / ".work/gnm_openxr_head.npz"
REVISION = "9873e611a3f2d6abb929a468d06880893bb2b16e"
SHA = "92b12b276fa9612c529ff58ff68847691ba31ec3551f498f8f7e32a5dc544229"
OUT = ROOT / "gnm_face"
sys.path.insert(0, str(SOURCE))


def main():
    if hashlib.sha256(WEIGHTS.read_bytes()).hexdigest() != SHA:
        raise ValueError("Unexpected model checksum")
    rev = subprocess.check_output(
        ["git", "-C", str(SOURCE), "rev-parse", "HEAD"], text=True
    ).strip()
    if rev != REVISION:
        raise ValueError("Expected google/GNM at " + REVISION)
    from gnm.shape import gnm_numpy

    model = gnm_numpy.GNM.from_custom_file(str(WEIGHTS))
    neutral = model()
    unit = np.eye(model.expression_dim, dtype=np.float32)
    delta = np.concatenate([model(expression=b) - neutral for b in np.array_split(unit, 9)])
    error = float(np.abs(delta - model.expression_basis).max())
    assert error < 1e-6 and delta.shape == (68, 17821, 3)
    usable = np.array(
        [not name.startswith(("eyes_look_", "tongue_")) for name in model.expression_names]
    )
    skin = model.vertex_groups[model.vertex_group_names.index("skin_exterior")] > 0.5
    triangles = model.triangles[skin[model.triangles].all(axis=1)]
    idx, inverse = np.unique(triangles.ravel(), return_inverse=True)
    assert skin[idx].all() and usable.sum() == 55
    landmarks = np.loadtxt(SOURCE / "gnm/shape/data/landmarks/head_sparse_68.txt")
    weights = landmarks[:, 1::2]
    weights /= weights.sum(axis=1)[:, None]
    coords = (neutral[landmarks[:, ::2].astype(int)] * weights[:, :, None]).sum(1)
    data = dict(
        vertices=neutral[idx].astype("<f4"),
        triangles=inverse.reshape(-1, 3).astype("<i4"),
        names=np.array(model.expression_names)[usable],
        deltas=delta[usable][:, idx].astype("<f4"),
        landmarks=coords.astype("<f4"),
        origin=idx.astype("<i4"),
        order=np.array(model.expression_names),
    )
    OUT.mkdir(exist_ok=True)
    np.savez_compressed(OUT / "surface.npz", **data)
    print(
        json.dumps(
            dict(
                commit=rev,
                model_sha256=SHA,
                channels_checked=len(unit),
                max_absolute_error=error,
                exported={k: v.shape for k, v in data.items()},
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
