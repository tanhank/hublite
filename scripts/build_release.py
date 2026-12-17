#!/usr/bin/env python3
"""Build HubLite standalone Linux release artifacts.

Produces in dist/:
  - hublite                        Single-file executable (Python zipapp + embedded ui/dist)
  - hublite-<ver>-linux.tar.gz     Portable tarball with binary, icon, desktop file, README
  - hublite_<deb_ver>_all.deb      Debian/Ubuntu package (when dpkg-deb is installed)
  - SHA256SUMS.txt                 SHA256 checksums for all artifacts
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_MAIN = ROOT / "app" / "main.py"
UI_DIR = ROOT / "ui"
UI_DIST = UI_DIR / "dist"


def detect_version() -> str:
    text = APP_MAIN.read_text()
    m = re.search(r'^VERSION\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
    return m.group(1) if m else "0.2.0-alpha.1"


def build_ui() -> None:
    if shutil.which("bun"):
        if not (UI_DIR / "node_modules").is_dir():
            subprocess.run(["bun", "install"], cwd=UI_DIR, check=True)
        subprocess.run(["bun", "run", "build"], cwd=UI_DIR, check=True)
    elif shutil.which("npm"):
        if not (UI_DIR / "node_modules").is_dir():
            subprocess.run(["npm", "install"], cwd=UI_DIR, check=True)
        subprocess.run(["npm", "run", "build"], cwd=UI_DIR, check=True)
    else:
        raise SystemExit("Neither `bun` nor `npm` found; build ui/dist first or pass --skip-ui-build.")


def build_single_binary(out_path: Path, version: str) -> None:
    if not (UI_DIST / "index.html").is_file():
        raise SystemExit(f"Missing {UI_DIST / 'index.html'}. Build the UI first.")

    with tempfile.TemporaryDirectory(prefix="hublite-zipapp-") as tmp:
        stage = Path(tmp) / "pkg"
        stage.mkdir()

        # Copy backend modules
        shutil.copy2(APP_MAIN, stage / "main.py")
        shutil.copytree(
            ROOT / "app" / "hublite",
            stage / "hublite",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        # Embed built UI assets
        shutil.copytree(UI_DIST, stage / "ui_dist")
        # Embed app icon
        assets_dir = stage / "assets"
        assets_dir.mkdir()
        shutil.copy2(ROOT / "assets" / "hublite.svg", assets_dir / "hublite.svg")

        # Entrypoint handles --version/--help before importing GTK/WebKit
        entrypoint = f'''"""HubLite single-file executable entrypoint."""
import sys

VERSION = {version!r}

if any(a in {{"-V", "--version"}} for a in sys.argv[1:]):
    print(f"HubLite {{VERSION}}")
    raise SystemExit(0)
if any(a in {{"-h", "--help"}} for a in sys.argv[1:]):
    print(
        f"HubLite {{VERSION}} — Lightweight GitHub desktop client for Linux\\n\\n"
        "Usage: hublite [OPTIONS]\\n\\n"
        "Options:\\n"
        "  -V, --version   Show version and exit\\n"
        "  -h, --help      Show this help message and exit\\n\\n"
        "Environment variables:\\n"
        "  HUBLITE_TOKEN       GitHub personal access token\\n"
        "  HUBLITE_CONFIG_DIR  Override config directory (~/.config/hublite)\\n"
        "  HUBLITE_DEBUG=1     Enable bridge/HTTP debug logs and WebKit inspector"
    )
    raise SystemExit(0)

import main  # noqa: E402

main.main()
'''
        (stage / "__main__.py").write_text(entrypoint)

        zipapp.create_archive(
            stage,
            target=out_path,
            interpreter="/usr/bin/env python3",
            compressed=True,
        )
        out_path.chmod(out_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def build_tarball(binary_path: Path, out_tar: Path, version: str) -> None:
    prefix = f"hublite-{version}"
    desktop = (ROOT / "packaging" / "dev.hublite.app.desktop").read_text()
    desktop = desktop.replace("@INSTALL_DIR@/run.sh", "hublite").replace(
        "@INSTALL_DIR@/assets/hublite.svg", "dev.hublite.app"
    )
    with tempfile.TemporaryDirectory(prefix="hublite-tar-") as tmp:
        td = Path(tmp) / prefix
        td.mkdir()
        shutil.copy2(binary_path, td / "hublite")
        shutil.copy2(ROOT / "assets" / "hublite.svg", td / "dev.hublite.app.svg")
        (td / "dev.hublite.app.desktop").write_text(desktop)
        shutil.copy2(ROOT / "README.md", td / "README.md")
        with tarfile.open(out_tar, "w:gz") as tf:
            tf.add(td, arcname=prefix)


def build_deb(binary_path: Path, out_dir: Path, version: str) -> Path | None:
    if not shutil.which("dpkg-deb"):
        return None
    # Debian versions use ~ for prereleases so 0.2.0~alpha.1 sorts before 0.2.0
    deb_ver = version.lstrip("v").replace("-", "~", 1)
    deb_path = out_dir / f"hublite_{deb_ver}_all.deb"
    with tempfile.TemporaryDirectory(prefix="hublite-deb-") as tmp:
        pkg = Path(tmp) / "pkg"
        (pkg / "DEBIAN").mkdir(parents=True)
        (pkg / "usr" / "local" / "bin").mkdir(parents=True)
        (pkg / "usr" / "share" / "applications").mkdir(parents=True)
        (pkg / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps").mkdir(parents=True)

        shutil.copy2(binary_path, pkg / "usr" / "local" / "bin" / "hublite")
        (pkg / "usr" / "local" / "bin" / "hublite").chmod(0o755)
        shutil.copy2(
            ROOT / "assets" / "hublite.svg",
            pkg / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps" / "dev.hublite.app.svg",
        )
        desktop = (ROOT / "packaging" / "dev.hublite.app.desktop").read_text()
        desktop = desktop.replace("@INSTALL_DIR@/run.sh", "/usr/local/bin/hublite").replace(
            "@INSTALL_DIR@/assets/hublite.svg", "dev.hublite.app"
        )
        (pkg / "usr" / "share" / "applications" / "dev.hublite.app.desktop").write_text(desktop)

        control = (
            f"Package: hublite\n"
            f"Version: {deb_ver}\n"
            f"Section: devel\n"
            f"Priority: optional\n"
            f"Architecture: all\n"
            f"Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-3.0, gir1.2-webkit2-4.1, python3-requests, git\n"
            f"Recommends: python3-keyring\n"
            f"Maintainer: HubLite Maintainers <noreply@github.com>\n"
            f"Description: Lightweight GitHub desktop client for Linux\n"
            f" Fast GitHub client with a github.com-like layout and first-class local Git.\n"
        )
        (pkg / "DEBIAN" / "control").write_text(control)
        subprocess.run(["dpkg-deb", "--build", "--root-owner-group", str(pkg), str(deb_path)], check=True)
    return deb_path


def write_checksums(artifacts: list[Path], out_file: Path) -> None:
    lines = []
    for path in sorted(artifacts, key=lambda p: p.name):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.name}")
    out_file.write_text("\n".join(lines) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build HubLite Linux release artifacts.")
    parser.add_argument("--version", default="", help="Override version string (e.g. v0.2.0-alpha.1)")
    parser.add_argument("--out-dir", default=str(ROOT / "dist"), help="Output directory (default: dist/)")
    parser.add_argument("--skip-ui-build", action="store_true", help="Use existing ui/dist without rebuilding")
    args = parser.parse_args()

    version = (args.version or detect_version()).lstrip("v")
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if not args.skip_ui_build:
        build_ui()

    binary = out_dir / "hublite"
    build_single_binary(binary, version)

    tarball = out_dir / f"hublite-v{version}-linux.tar.gz"
    build_tarball(binary, tarball, version)

    artifacts = [binary, tarball]
    deb = build_deb(binary, out_dir, version)
    if deb is not None:
        artifacts.append(deb)

    sums = out_dir / "SHA256SUMS.txt"
    write_checksums(artifacts, sums)

    print(f"Built HubLite v{version} artifacts in {out_dir}:")
    for p in [*artifacts, sums]:
        print(f"  - {p.name} ({p.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
