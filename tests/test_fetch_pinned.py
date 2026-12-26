# SPDX-License-Identifier: Apache-2.0
"""`scripts/fetch_pinned.py` and the KLayout cache wiring of `.github/workflows/ci.yml`.

`www.klayout.org` is the only source of the pinned KLayout `.deb`, and an
unreachable one used to stall `Install the pinned tools` for nine minutes
before the strict suite reported every tool missing. The workflow now restores
the package from an Actions cache keyed on its checksum, and the fetch script
accepts what is already at `--out` only after verifying it, then falls back to
the host. These checks replay that on localhost; no external tool or network
is needed.
"""

from __future__ import annotations

import hashlib
import http.server
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "fetch_pinned.py"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"

DEB = "klayout_0.30.12-1_amd64.deb"
PACKAGE = bytes(range(256)) * 37
PACKAGE_SHA = hashlib.sha256(PACKAGE).hexdigest()
CORRUPT = b"not the package"


class PackageServer:
    """Serves `body` at every path on localhost and records each request."""

    def __init__(self, body: bytes):
        server = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                server.requests.append(self.path)
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: object) -> None:
                pass

        self.requests: list[str] = []
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        host, port = self.httpd.server_address[:2]
        return f"http://{host}:{port}/{DEB}"

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def refused_url() -> str:
    """A localhost URL on a port nothing listens on, so connections are refused."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{sock.getsockname()[1]}/{DEB}"


class SilentHost:
    """Completes TCP handshakes into its backlog but never answers a request."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.sock.getsockname()[1]}/{DEB}"

    def close(self) -> None:
        self.sock.close()


class FetchPinnedTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.out = self.dir / DEB

    def fetch(self, *urls: str, timeout: str = "5", retry: str = "0") -> subprocess.CompletedProcess:
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--label",
                "KLayout",
                "--timeout",
                timeout,
                "--retry",
                retry,
                "--retry-delay",
                "0",
                "--out",
                str(self.out),
                "--sha256",
                PACKAGE_SHA,
                *urls,
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def test_a_cache_hit_installs_the_pinned_package_without_the_host(self) -> None:
        """The recovery path, and its precondition: an earlier run on this branch,
        the default branch or the pull request's base branch saved the package
        under `klayout-deb-<sha256>`, so `actions/cache/restore` has put it back
        at `--out` before the fetch. Neither URL is then contacted."""
        self.out.write_bytes(PACKAGE)
        server = PackageServer(CORRUPT)
        self.addCleanup(server.close)
        result = self.fetch(refused_url(), server.url)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.out.read_bytes(), PACKAGE)
        self.assertEqual(server.requests, [])
        self.assertIn("cached candidate", result.stdout)
        self.assertIn("sha256 verified", result.stdout)

    def test_without_a_cache_hit_an_unreachable_host_fails_naming_the_acquisition(self) -> None:
        """A cold cache has nothing to fall back to: the fetch gives up after
        its bounded retries with a diagnostic that identifies KLayout."""
        result = self.fetch(refused_url(), retry="2")
        self.assertEqual(result.returncode, 1)
        self.assertFalse(self.out.exists())
        self.assertIn("KLayout: acquisition failed", result.stderr)
        self.assertIn("checksum verification", result.stderr)
        self.assertEqual(len(re.findall(r"^KLayout: attempt \d of 3 failed: ", result.stderr, re.MULTILINE)), 3)

    def test_corrupt_cached_bytes_are_removed_and_replaced_by_a_verified_download(self) -> None:
        self.out.write_bytes(CORRUPT)
        server = PackageServer(PACKAGE)
        self.addCleanup(server.close)
        result = self.fetch(server.url)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.out.read_bytes(), PACKAGE)
        self.assertEqual(server.requests, [f"/{DEB}"])
        self.assertIn("cached candidate", result.stderr)
        self.assertIn("rejected and removed", result.stderr)
        self.assertIn(PACKAGE_SHA, result.stderr)

    def test_corrupt_cache_and_corrupt_download_install_nothing(self) -> None:
        """Mismatched bytes from every candidate never reach `--out`, and the
        diagnostic names the acquisition and the checksum."""
        self.out.write_bytes(CORRUPT)
        server = PackageServer(b"also not the package")
        self.addCleanup(server.close)
        result = self.fetch(server.url, retry="1")
        self.assertEqual(result.returncode, 1)
        self.assertFalse(self.out.exists())
        self.assertEqual(list(self.dir.iterdir()), [])
        self.assertEqual(server.requests, [f"/{DEB}", f"/{DEB}"])
        self.assertIn("KLayout: acquisition failed", result.stderr)
        self.assertIn("checksum mismatch", result.stderr)
        failures = re.findall(r"^KLayout: attempt \d of 2 failed: (.*checksum mismatch)", result.stderr, re.MULTILINE)
        self.assertEqual(len(failures), 2)

    def test_an_unanswering_host_gives_up_after_the_timeout_not_after_minutes(self) -> None:
        silent = SilentHost()
        self.addCleanup(silent.close)
        started = time.monotonic()
        result = self.fetch(silent.url, timeout="0.5", retry="1")
        elapsed = time.monotonic() - started
        self.assertEqual(result.returncode, 1)
        self.assertLess(elapsed, 10)
        self.assertIn("timed out", result.stderr)
        self.assertFalse(self.out.exists())

    def test_a_download_becomes_the_output_only_once_it_verifies(self) -> None:
        server = PackageServer(PACKAGE)
        self.addCleanup(server.close)
        result = self.fetch(server.url)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(hashlib.sha256(self.out.read_bytes()).hexdigest(), PACKAGE_SHA)
        self.assertEqual([p.name for p in self.dir.iterdir()], [DEB])

    def test_the_next_url_is_tried_when_one_is_unreachable(self) -> None:
        server = PackageServer(PACKAGE)
        self.addCleanup(server.close)
        result = self.fetch(refused_url(), server.url)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.out.read_bytes(), PACKAGE)


class WorkflowWiringTest(unittest.TestCase):
    def test_the_cache_and_the_fetch_pin_the_same_package(self) -> None:
        """The cache key is the verified checksum and the restored path is the
        fetch's `--out`, so a checksum bump can never restore an old package; the
        save runs only for a run that actually fetched; and the CLI package and
        the Python bindings are pinned to one KLayout version."""
        text = WORKFLOW.read_text(encoding="utf-8")
        deb, url = re.search(
            r"KLAYOUT_DEB: (\S+)\n\s+KLAYOUT_DEB_SHA256: (?:[0-9a-f]{64})\n\s+KLAYOUT_DEB_URL: (\S+)",
            text,
        ).groups()
        self.assertEqual(deb, DEB)
        self.assertTrue(url.endswith(f"/Ubuntu-24/{deb}"))
        self.assertEqual(text.count("key: klayout-deb-${{ env.KLAYOUT_DEB_SHA256 }}"), 2)
        self.assertEqual(text.count("path: ${{ runner.temp }}/${{ env.KLAYOUT_DEB }}"), 2)
        self.assertIn('--out "$RUNNER_TEMP/$KLAYOUT_DEB" --sha256 "$KLAYOUT_DEB_SHA256"', text)
        self.assertRegex(
            text,
            r"if: steps\.klayout_cache\.outputs\.cache-hit != 'true'\n"
            r"\s+continue-on-error: true\n"
            r"\s+uses: actions/cache/save@v6",
        )
        self.assertIn('sudo apt-get install -y "./$KLAYOUT_DEB" ngspice=', text)
        self.assertIn(f"python -m pip install klayout=={deb.split('_')[1].rsplit('-', 1)[0]} ", text)


if __name__ == "__main__":
    unittest.main()
