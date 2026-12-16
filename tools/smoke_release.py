"""Exercise extracted Windows binaries from a clean working directory."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time
import zipfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("package", type=Path, help="Release ZIP or built application folder")
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--expect-gpu", action="store_true", help="Require a GPU reading on a supported host")
    args = parser.parse_args()
    folder = args.package.resolve()
    with tempfile.TemporaryDirectory(prefix="systemscope-test-") as tmp:
        work = Path(tmp)
        if folder.is_file():
            with zipfile.ZipFile(folder) as archive:
                archive.extractall(work / "unpacked")
            folder = work / "unpacked" / "SystemScope"
        cli = folder / "SystemScope-CLI.exe"
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        env.pop("PYTHONHOME", None)
        windows = Path(os.environ["SystemRoot"])
        env["PATH"] = os.pathsep.join([str(windows), str(windows / "System32")])
        for options, expected in [([], "Logical processors"), (["processes", "--search", str(os.getpid())], "1 shown / 1 matched")]:
            result = subprocess.run([cli, *options, "--interval", "0.5", "--count", "1"],
                                    cwd=work, env=env, capture_output=True, timeout=60, check=True)
            assert expected.encode() in result.stdout, result.stdout
        db = work / "release smoke.sqlite"
        gui = subprocess.Popen([folder / "SystemScope.exe", "--interval", "0.5", "--database", db],
                               cwd=work, env=env)
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if gui.poll() is not None:
                    raise RuntimeError(f"Dashboard exited early ({gui.returncode})")
                if db.exists():
                    with closing(sqlite3.connect(db)) as conn:
                        if conn.execute("SELECT count(*) FROM sqlite_master WHERE name='samples'").fetchone()[0]:
                            count = conn.execute("SELECT count(*) FROM samples WHERE cpu BETWEEN 0 AND 100 "
                                                 "AND memory BETWEEN 0 AND 100").fetchone()[0]
                            if count >= 6:
                                break
                time.sleep(0.25)
            else:
                raise TimeoutError("Dashboard did not persist six valid CPU and RAM readings")
            script = Path(__file__).with_name("check_windows.ps1")
            command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                       str(script), "-ProcessId", str(gui.pid)]
            if args.screenshots:
                command.extend(["-CaptureDirectory", str(args.screenshots.resolve())])
            subprocess.run(command, check=True, timeout=45)
            assert gui.wait(timeout=20) == 0
            with closing(sqlite3.connect(db)) as conn:
                assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
                if args.expect_gpu:
                    gpu = conn.execute("SELECT min(gpu), max(gpu) FROM samples").fetchone()
                    assert gpu[0] is not None and 0 <= gpu[0] <= gpu[1] <= 100, gpu
                    print(f"PASS: recorded GPU utilization ranged from {gpu[0]:.1f}% to {gpu[1]:.1f}%.")
            print(f"PASS: both CLI views, desktop, history window, {count} live samples, clean exit and database integrity.")
        finally:
            if gui.poll() is None:
                gui.kill()
                gui.wait()


if __name__ == "__main__":
    main()
