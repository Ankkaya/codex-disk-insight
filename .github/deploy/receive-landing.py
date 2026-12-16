"""Root-owned SSH forced command for the unprivileged cdi-landing account."""

import fcntl
import gzip
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile


SITE = Path("/var/www/codex-disk-insight")
INBOX = Path("/var/lib/cdi-landing/incoming")


def receive(stream, stage):
    # Copy regular files only. Never apply archive links, owners or permissions.
    with gzip.GzipFile(fileobj=stream, mode="rb") as data:
        with tarfile.open(fileobj=data, mode="r|") as archive:
            for entry in archive:
                path = Path(entry.name)
                if path.is_absolute() or ".." in path.parts:
                    raise ValueError("Invalid landing path")
                if entry.isdir():
                    continue
                if not entry.isfile():
                    raise ValueError("Only regular files are accepted")
                target = stage / path
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(entry) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)

        # Check the gzip trailer even when tar has already reached its end marker.
        while data.read(65536):
            pass

    index = stage / "index.html"
    if not index.is_file() or not index.stat().st_size:
        raise ValueError("Missing or empty index.html")


def publish(stage):
    # Keep each replacement atomic and switch the entry point last.
    index = stage / "index.html"
    for source in stage.rglob("*"):
        if source.is_file() and source != index:
            target = SITE / source.relative_to(stage)
            target.parent.mkdir(parents=True, exist_ok=True)
            source.replace(target)
    index.replace(SITE / "index.html")


def main():
    command = os.environ.get("SSH_ORIGINAL_COMMAND")
    if command not in ("deploy", "verify"):
        raise SystemExit("Only landing page transfers are allowed")
    os.umask(0o022)
    with (INBOX / "deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(dir=INBOX) as tmp:
            stage = Path(tmp)
            receive(sys.stdin.buffer, stage)
            if command == "deploy":
                publish(stage)
                print("Landing page published")
            else:
                print("Landing archive verified")


if __name__ == "__main__":
    main()
