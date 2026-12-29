"""Builds the exe and the zip; with --publish, also puts them on GitHub as a release.

    python release.py                        build only
    python release.py --publish "what's new" build, then release the version in updater.py

Before publishing: raise VERSION in updater.py, commit and push. Needs PyInstaller and gh.
The update button in older versions offers whatever is published here.
"""

import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import updater

HERE = Path(__file__).resolve().parent
NAME = "Wukong Death Counter"
EXE, ZIP = HERE / "dist" / f"{NAME}.exe", HERE / "dist" / f"{NAME}.zip"


def run(*cmd):
    return subprocess.run(cmd, cwd=HERE, check=True, capture_output=True, text=True).stdout.strip()


def build():
    with tempfile.TemporaryDirectory() as tmp:
        run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--noconsole",
            "--icon", str(HERE / "icon.ico"), "--name", NAME, "--distpath", str(HERE / "dist"),
            "--workpath", tmp, "--specpath", tmp, "wukong_death_counter.pyw")
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(HERE / "share" / "HOW TO USE.txt", "HOW TO USE.txt")
        z.write(EXE, EXE.name)
    print(f"built {updater.VERSION}: {EXE.name}, {ZIP.name}")


def publish(notes):
    if run("git", "status", "--porcelain"):
        sys.exit("commit your changes first")
    run("git", "fetch", "origin")
    if run("git", "rev-parse", "HEAD") != run("git", "rev-parse", "@{upstream}"):
        sys.exit("push your commits first")
    build()
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for source, name in ((EXE, updater.ASSET), (ZIP, Path(updater.ASSET).stem + ".zip")):
            target = Path(tmp) / name
            target.write_bytes(source.read_bytes())
            files.append(str(target))
        tag = f"v{updater.VERSION}"
        print(run("gh", "release", "create", tag, *files, "--repo", updater.REPO,
                  "--target", run("git", "rev-parse", "HEAD"), "--title", tag, "--notes", notes))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--publish":
        publish(sys.argv[2])
    elif len(sys.argv) == 1:
        build()
    else:
        sys.exit(__doc__)
