"""Package the verified extension, examples, offline gallery, guide and test results."""

import hashlib
import json
import re
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
parts = ["tests", "fbx", "examples", "metrics"]
reports = {p: json.loads((root / f".work/{p}.json").read_text(encoding="utf8")) for p in parts}
assert len(reports["tests"]) == 31
assert reports["fbx"]["before"] == reports["fbx"]["after"] == 106
assert reports["fbx"]["same_names"] and reports["fbx"]["max_peak_error"] < 4e-9
assert reports["examples"]["same_coordinates"] and reports["examples"]["images_packed"]
assert len(reports["metrics"]) == 106
generated = list(reports["metrics"].items())[-65:]
assert all(
    row["affected"] and row["reversed_normals"] == 0 and row["extreme_edges"] == 0
    for _, row in generated
)
addon = root / "gnm_face-0.1.0.zip"
with zipfile.ZipFile(addon) as z:
    assert z.testzip() is None
    source_files = z.namelist()
    for name in source_files:
        assert z.read(name) == (root / "gnm_face" / name).read_bytes()
reports["extension_sha256"] = hashlib.sha256(addon.read_bytes()).hexdigest()
reports["blender"] = "5.3.0"
(root / "Verification.json").write_text(json.dumps(reports, indent=2), encoding="utf8")
files = [
    addon,
    root / "Shino - GNM Face.blend",
    root / "examples/Shino - Base.blend",
    root / "README.md",
    root / "GUIDE.md",
    root / "LICENSE",
    root / "NOTICE.txt",
    root / "Technical notes.md",
    root / "Compare expressions.html",
    root / "Verification.json",
]
files += sorted((root / "tools").glob("*.py")) + [root / "tools/gallery.html"]
files += sorted((root / "docs").glob("*.webp"))
files += [root / "gnm_face" / name for name in source_files]
members = {p.relative_to(root).as_posix(): p for p in files}
# In the portable kit, the four download links point to the bundled files.
readme = (root / "README.md").read_text(encoding="utf8")
portable = re.sub(r"https://github\.com/[^/]+/[^/]+/raw/refs/heads/main/", "", readme)
portable = portable.replace("Download the Blender extension · v0.1.0", "Blender extension · v0.1.0")
portable = portable.replace("Download **`gnm_face-0.1.0.zip`** using the extension link above.",
                            "Find **`gnm_face-0.1.0.zip`** in this folder.")
portable = portable.replace("download the offline comparison", "open the offline comparison")
portable = portable.replace(" and open the saved HTML in a browser", " in a browser")
members.pop("README.md")
out = root / "GNM Face Transfer - Complete Kit.zip"
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    z.writestr("README.md", portable.encode("utf8"))
    for name, path in members.items():
        z.write(path, name)
with zipfile.ZipFile(out) as z:
    assert z.testzip() is None
    assert z.read("README.md") == portable.encode("utf8")
    for name, path in members.items():
        assert z.read(name) == path.read_bytes()
print("Verified", out.name, out.stat().st_size, "bytes", len(members)+1, "members")
print("Extension SHA256", reports["extension_sha256"])
