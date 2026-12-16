"""Assemble the portable folder and ZIP after a successful PyInstaller build."""
from hashlib import sha256
import argparse
from importlib.metadata import distribution
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    folder = args.dist / "SystemScope"
    for exe in ("SystemScope.exe", "SystemScope-CLI.exe"):
        if not (folder / exe).is_file():
            raise SystemExit(f"Build {exe} first")
    for filename in ("README.md", "LICENSE", "THIRD-PARTY.md"):
        shutil.copy2(ROOT / filename, folder)
    for directory in ("docs", "licenses"):
        shutil.copytree(ROOT / directory, folder / directory, dirs_exist_ok=True)
    boot = distribution("pyinstaller")
    notice = next(f for f in boot.files if f.name == "COPYING.txt" and ".dist-info" in str(f))
    shutil.copy2(boot.locate_file(notice), folder / "licenses/PyInstaller.txt")
    archive = Path(shutil.make_archive(str(args.dist / "SystemScope-windows-x64"), "zip",
                                      root_dir=folder.parent, base_dir=folder.name))
    digest = sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
    print(f"{archive.name}  {archive.stat().st_size:,} bytes  SHA-256 {digest}")


if __name__ == "__main__":
    main()
