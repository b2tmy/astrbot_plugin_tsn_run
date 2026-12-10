#!/usr/bin/env python3
"""把插件打包成 AstrBot 可直接上传的 zip。"""
from __future__ import annotations

import fnmatch
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
NAME = "astrbot_plugin_tsn_run"

EXCLUDE_PREFIXES = ("dist/", "tests/", "data/", "__pycache__/")
EXCLUDE_GLOBS = ("*.pyc", "*.pyo", ".token_*", "*.log")


def _skip(rel: Path) -> bool:
    text = rel.as_posix()
    if text.startswith(EXCLUDE_PREFIXES):
        return True
    if any(part in {"__pycache__", ".git"} for part in rel.parts):
        return True
    return any(fnmatch.fnmatch(rel.name, pattern) for pattern in EXCLUDE_GLOBS)


def main() -> None:
    if DIST.exists():
        shutil.rmtree(DIST)
    out = DIST / NAME
    files = [p for p in ROOT.rglob("*") if p.is_file() and not _skip(p.relative_to(ROOT))]
    for src in files:
        dest = out / src.relative_to(ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)

    archive = DIST / f"{NAME}.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # AstrBot 把 namelist()[0] 当插件根目录，必须是目录项
        zf.writestr(f"{NAME}/", "")
        for src in sorted(files, key=lambda p: p.as_posix()):
            zf.write(src, (Path(NAME) / src.relative_to(ROOT)).as_posix())

    with zipfile.ZipFile(archive) as zf:
        first = zf.namelist()[0]
        if not first.endswith("/"):
            raise SystemExit(f"zip 首项不是目录: {first}")

    print(f"files {len(files)}")
    print(out)
    print(archive)


if __name__ == "__main__":
    main()
