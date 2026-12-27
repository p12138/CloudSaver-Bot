#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Sync React Native source from app/ to the ASCII build mirror H:/CSAppBuild.

The mirror is a separate copy (not a hardlink tree). Editors that write via
temp-file + rename break hardlinks, so Metro started from H:/CSAppBuild can
keep serving stale bundles after source edits. Run this script before any
Metro hot-reload or Gradle build.
"""

import argparse
import hashlib
import os
import shutil
import sys

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app')
DST = r'H:/CSAppBuild'
EXCLUDE_DIRS = {'node_modules', 'android', 'ios', '.git', '__pycache__', '.bundle', '.github'}


def digest(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--dry-run', action='store_true', help='list files to sync without writing')
    ap.add_argument('--src', default=SRC)
    ap.add_argument('--dst', default=DST)
    args = ap.parse_args()

    src, dst = os.path.abspath(args.src), os.path.abspath(args.dst)
    if not os.path.isdir(src) or not os.path.isdir(dst):
        print('ERROR: src or dst missing: %s / %s' % (src, dst), file=sys.stderr)
        return 2

    changed = []
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
        rel_dir = os.path.relpath(root, src)
        target_dir = dst if rel_dir == '.' else os.path.join(dst, rel_dir)
        for name in files:
            s = os.path.join(root, name)
            t = os.path.join(target_dir, name)
            if not os.path.isfile(t) or digest(s) != digest(t):
                changed.append((s, t))

    for s, t in changed:
        rel = os.path.relpath(s, src)
        print(('WOULD SYNC ' if args.dry_run else 'SYNC ') + rel)
        if not args.dry_run:
            os.makedirs(os.path.dirname(t), exist_ok=True)
            shutil.copyfile(s, t)

    print('MIRROR_SYNC_%s count=%d' % ('DRY' if args.dry_run else 'OK', len(changed)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
