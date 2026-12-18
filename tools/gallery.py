"""Create the portable comparison page from the two Blender render sets."""

import base64
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from gnm_face.recipes import PRESETS  # noqa: E402

poses = {
    "Neutral": {},
    "Grin": {**PRESETS["Smile"], "jaw_drop": 0.55},
    "Wink": {"eyes_closed_l": 1.0, "lip_corner_puller_l": 0.8, "cheek_raiser_l": 0.38},
    **PRESETS,
}
out = root / ".work/gallery"
images = {}
for name in poses:
    images[name] = {}
    for camera in ["front", "angle"]:
        images[name][camera] = []
        for actor in ["gnm", "avatar"]:
            data = (
                out / (actor + "-" + name.replace(" ", "_") + "-" + camera + ".webp")
            ).read_bytes()
            assert data[:4] == b"RIFF" and data[8:12] == b"WEBP"
            images[name][camera].append("data:image/webp;base64," + base64.b64encode(data).decode())
html = (root / "tools/gallery.html").read_text(encoding="utf8")
html = html.replace("/*IMAGES*/", json.dumps(images)).replace("/*POSES*/", json.dumps(poses))
(root / "Compare expressions.html").write_text(html, encoding="utf8")
