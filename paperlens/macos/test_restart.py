"""Run only on an idle Mac. This stops the managed API and verifies recovery."""
from pathlib import Path
from urllib.request import urlopen
import json
import os
import signal
import subprocess
import time

root = Path(__file__).resolve().parents[2]


def listener(port):
    result = subprocess.run(["lsof", "-nP", "-t", "-iTCP:" + str(port), "-sTCP:LISTEN"],
                            capture_output=True, text=True)
    return int(result.stdout.strip()) if result.stdout.strip() else None


def wait_ready(old=None):
    start = time.monotonic()
    while time.monotonic() - start < 60:
        try:
            pid = listener(8000)
            if pid and pid != old:
                with urlopen("http://127.0.0.1:5173/api/v1/health", timeout=2) as response:
                    if json.load(response)["status"] == "ok":
                        print("Ready", pid, round(time.monotonic()-start, 2), "seconds", flush=True)
                        return pid
        except (OSError, ValueError):
            pass
        time.sleep(.25)
    raise TimeoutError("PaperLens API did not become ready")


def ps(pid, column):
    return subprocess.check_output(["ps", "-p", str(pid), "-o", column+"="], text=True).strip()


if __name__ == "__main__":
    app = root / "PaperLens.app"
    subprocess.run(["open", str(app)], check=True)
    old = wait_ready()
    parent = int(ps(old, "ppid"))
    if (ps(parent, "command") != str(app / "Contents/MacOS/PaperLens")
            or "uvicorn app.main:app" not in ps(old, "command")):
        raise RuntimeError("Refusing to stop an unmanaged API")
    front = listener(5173)
    subprocess.run(["open", str(app)], check=True)
    time.sleep(2)
    assert listener(8000) == old and listener(5173) == front
    os.kill(old, signal.SIGTERM)
    new = wait_ready(old)
    assert int(ps(new, "ppid")) == parent and listener(5173) == front
    print("PASS reopen and backend recovery")
