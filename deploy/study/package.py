"""Build the isolated study package without agent, data, keys, or other services."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[2]
src = root / "src"
out = root / "build" / "keysdetc-study.zip"
out.parent.mkdir(exist_ok=True)
with ZipFile(out, "w", compression=ZIP_DEFLATED) as release:
    for p in ["__init__.py", "common/__init__.py", "common/zones.py",
              "common/manhattan.py", "common/features.py",
              "study/__init__.py", "study/__main__.py", "study/models.py",
              "study/results.py", "study/service.py", "study/exercise.html", "study/exercise.js"]:
        release.write(src / "keysdetc" / p, "keysdetc/" + p)
    for p in ("keysdetc-study.service", "README.md"):
        release.write(root / "deploy/study" / p, p)
print(out)
