#!/usr/bin/env python3
"""Build a self-contained POSIX shell installer from tracked release files."""
import base64
import io
import tarfile
files = ['install.sh', 'easynews_player.py', 'configure.py', 'easynews.lua']
out = io.BytesIO()
with tarfile.open(fileobj=out, mode='w:gz') as archive:
    for name in files:
        archive.add(name, arcname=name)
print("""#!/bin/sh
set -eu
umask 077
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT HUP INT TERM
base64 -d > "$work/payload.tar.gz" <<'EASYNEWS_PAYLOAD'""")
print(base64.encodebytes(out.getvalue()).decode().rstrip())
print("""EASYNEWS_PAYLOAD
tar -xzf "$work/payload.tar.gz" -C "$work"
sh "$work/install.sh" """)
