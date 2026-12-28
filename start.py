"""Cross-platform launcher. Keep the evaluator environment separate from development."""

import os
from pathlib import Path
import subprocess
import sys
import venv


def main():
    if sys.version_info[:2] != (3, 12):
        sys.exit("Use Python 3.12. On Windows try py -3.12 start.py")
    os.chdir(Path(__file__).resolve().parent)
    env = Path(".demo-venv")
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        venv.create(env, with_pip=True)
    lock = Path("requirements.lock").read_bytes()
    marker = env / "installed.lock"
    if not marker.exists() or marker.read_bytes() != lock:
        subprocess.run(
            [python, "-m", "pip", "install", "-r", "requirements.lock"], check=True
        )
        subprocess.run([python, "-m", "pip", "check"], check=True)
        marker.write_bytes(lock)
    args = sys.argv[1:] or ["--demo"]
    return subprocess.call([python, "run.py", *args])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
