"""Downloads the natural voice into the app folder before the installers are made (325 MB, checked against its fingerprint)."""
import hashlib
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = open(os.path.join(ROOT, "paperglide", "voice.py"), encoding="utf-8").read()
size, sha, url = re.search(r'"kokoro.onnx": \((\d+), "(\w+)", "([^"]+)"\)', src).groups()
dst = os.path.join(ROOT, "paperglide", "assets", "voice", "kokoro.onnx")


def good():
    if not os.path.exists(dst) or os.path.getsize(dst) != int(size):
        return False
    h = hashlib.sha256()
    with open(dst, "rb") as fh:
        while b := fh.read(1 << 20):
            h.update(b)
    return h.hexdigest() == sha


if not good():
    subprocess.run(["curl", "-fL", "--retry", "6", "--retry-all-errors", "-sS", "-o", dst, url], check=True)
if not good():
    sys.exit("The voice file is not complete.")
print("The voice is ready.")
