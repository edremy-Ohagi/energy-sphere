"""Build a clean Windows distribution without reading the user's local ledger."""

from __future__ import annotations

import hashlib
import importlib.metadata
import os
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

from clue_recorder import APP_EXECUTABLE, APP_NAME, APP_SLUG, __version__

ROOT = Path(__file__).resolve().parent
PUBLIC_FILES = ["README.md", "CHANGELOG.md", "THIRD_PARTY_NOTICES.md", "启动线索记录器.cmd", "examples/Ar.example.txt"]


def create_release_archive(executable: Path, output_dir: Path, *, project_root: Path = ROOT) -> Path:
    """Package an allowlist, even when a personal database exists beside the source."""
    output_dir.mkdir(parents=True, exist_ok=True)
    archive = output_dir / f"{APP_SLUG}-{__version__}-Windows-x64.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as package:
        package.write(executable, APP_EXECUTABLE)
        for name in PUBLIC_FILES:
            package.write(project_root / name, name)
        for name in ["PySide6_Essentials", "shiboken6", "pyinstaller"]:
            distribution = importlib.metadata.distribution(name)
            for file in distribution.files or []:
                lower = str(file).lower().replace("\\", "/")
                if "/licenses/" in lower and distribution.locate_file(file).is_file():
                    relative = lower.split("/licenses/", 1)[1]
                    package.write(distribution.locate_file(file), f"third-party-licenses/{name}/{relative}")
        python_license = Path(sys.base_prefix) / "LICENSE.txt"
        if python_license.exists():
            package.write(python_license, "third-party-licenses/Python/LICENSE.txt")
    return archive


def write_checksums(executable: Path, archive: Path, output_dir: Path) -> Path:
    checksum = output_dir / "SHA256SUMS.txt"
    checksum.write_text(
        "\n".join(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}" for path in [executable, archive])
        + "\n",
        encoding="utf-8",
    )
    return checksum


def main():
    build = ROOT / "build" / "public"
    build.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtWidgets import QApplication

    from clue_recorder.style import app_icon

    _app = QApplication.instance() or QApplication([])
    png = QBuffer()
    png.open(QIODevice.OpenModeFlag.WriteOnly)
    app_icon().pixmap(256, 256).save(png, "PNG")
    image = bytes(png.data())
    icon_path = build / "app.ico"
    icon_path.write_bytes(
        struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(image), 22) + image
    )
    version_info = build / "version-info.txt"
    version_info.write_text(
        "VSVersionInfo(ffi=FixedFileInfo(filevers=(1,0,0,0),prodvers=(1,0,0,0),mask=0x3f,flags=0,OS=0x40004,fileType=1,subtype=0,date=(0,0)),"
        "kids=[StringFileInfo([StringTable('040904B0',["
        f"StringStruct('CompanyName','edremy'),StringStruct('FileDescription',{APP_NAME!r}),"
        f"StringStruct('ProductName',{APP_NAME!r}),StringStruct('OriginalFilename',{APP_EXECUTABLE!r}),"
        f"StringStruct('FileVersion',{__version__!r}),StringStruct('ProductVersion',{__version__!r})"
        "])]),VarFileInfo([VarStruct('Translation',[1033,1200])])])",
        encoding="utf-8",
    )
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",
        "--noupx",
        "--name",
        Path(APP_EXECUTABLE).stem,
        "--icon",
        str(icon_path),
        "--version-file",
        str(version_info),
        "--distpath",
        str(build / "bin"),
        "--workpath",
        str(build / "pyinstaller"),
        "--specpath",
        str(build),
        "--exclude-module",
        "tkinter",
        "--exclude-module",
        "unittest",
        "--exclude-module",
        "PySide6.QtWebEngineCore",
        "--exclude-module",
        "PySide6.QtQml",
        "--exclude-module",
        "PySide6.QtQuick",
        "--exclude-module",
        "PySide6.QtTest",
        str(ROOT / "run.py"),
    ]
    print(f"Building {APP_EXECUTABLE}; progress is in build/public/package.log", flush=True)
    with (build / "package.log").open("w", encoding="utf-8") as log:
        subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    executable = build / "bin" / APP_EXECUTABLE
    output = ROOT / "release" / "public"
    archive = create_release_archive(executable, output)
    checksum = write_checksums(executable, archive, output)
    print(f"Executable: {executable} ({executable.stat().st_size / 1024**2:.1f} MiB)")
    print(f"Clean distribution (no personal data): {archive}")
    print(f"Checksums: {checksum}")


if __name__ == "__main__":
    main()
