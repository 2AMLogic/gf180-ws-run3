#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Fetch a checksum-pinned file, keeping a copy that is already at `--out`.

    fetch_pinned.py --out OUT --sha256 HEX [--label TEXT] [--timeout SECS]
                    [--retry N] [--retry-delay SECS] URL [URL ...]

An existing `OUT` whose SHA-256 is the pinned one is accepted without any
network access. One that fails the checksum is deleted before anything is
downloaded, so bad bytes never survive to be installed. Each URL is then tried
in turn, and a download replaces `OUT` only after its SHA-256 matches. When no
candidate passes, the exit status is 1 and the diagnostic names the
acquisition and the checksum verification.

CI restores `OUT` from an Actions cache keyed on the checksum before running
this, so a cache hit is the recovery path when the host is unreachable.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import os
from pathlib import Path
import re
import shutil
import sys
import time
import urllib.request

CHUNK = 1 << 20


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def attempt_download(url: str, dest: Path, timeout: float, expected: str) -> str | None:
    """Download `url` to `dest`; return why it failed, or `None` once `dest` verifies."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response, dest.open("wb") as out:
            shutil.copyfileobj(response, out)
    except (OSError, http.client.HTTPException, ValueError) as err:
        return f"{url}: {err}"
    actual = sha256_of(dest)
    if actual != expected:
        return f"{url}: checksum mismatch (got {actual})"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="where the verified file must be")
    parser.add_argument("--sha256", required=True, help="the pinned SHA-256 hex digest")
    parser.add_argument("--label", help="names the artifact in the diagnostics (default: OUT's name)")
    parser.add_argument("--timeout", type=float, default=20.0, help="seconds per network operation (default: 20)")
    parser.add_argument("--retry", type=int, default=3, help="further attempts per URL (default: 3)")
    parser.add_argument("--retry-delay", type=float, default=5.0, help="seconds between attempts (default: 5)")
    parser.add_argument("urls", nargs="+", metavar="URL")
    args = parser.parse_args()

    expected = args.sha256.lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        parser.error("--sha256 must be 64 hex digits")
    if args.retry < 0 or args.timeout <= 0 or args.retry_delay < 0:
        parser.error("--timeout must be positive and --retry, --retry-delay not negative")

    out = args.out
    label = args.label or out.name

    def say(message: str) -> None:
        print(f"{label}: {message}", flush=True)

    def warn(message: str) -> None:
        print(f"{label}: {message}", file=sys.stderr, flush=True)

    rejected = []
    if out.exists():
        actual = sha256_of(out)
        if actual == expected:
            say(f"cached candidate {out} accepted, sha256 verified ({out.stat().st_size} bytes); nothing downloaded")
            return 0
        warn(f"cached candidate {out} rejected and removed: checksum mismatch (expected {expected}, got {actual})")
        rejected.append(f"{out}: checksum mismatch (got {actual})")
        out.unlink()

    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(f"{out.name}.{os.getpid()}.part")
    attempts = args.retry + 1
    for url in args.urls:
        for attempt in range(1, attempts + 1):
            if attempt > 1:
                time.sleep(args.retry_delay)
            say(f"downloading {url} (attempt {attempt} of {attempts})")
            failure = attempt_download(url, part, args.timeout, expected)
            if failure is None:
                os.replace(part, out)
                say(f"{url} accepted, sha256 verified ({out.stat().st_size} bytes)")
                return 0
            part.unlink(missing_ok=True)
            warn(f"attempt {attempt} of {attempts} failed: {failure}")
        rejected.append(failure)

    print(
        f"{label}: acquisition failed: no candidate passed checksum verification for "
        f"{out.name} (sha256 {expected}); nothing was installed",
        file=sys.stderr,
    )
    for reason in rejected:
        print(f"{label}:   {reason}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
