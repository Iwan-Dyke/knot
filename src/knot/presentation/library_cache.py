"""Owner-local receipts for reusing verified offline exports."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Any

from knot.shared.storage import atomic_json, digest


def receipt_path(root: Path, output: Path) -> Path:
    cache = Path(os.environ.get('XDG_CACHE_HOME', ''))
    if not cache.is_absolute():
        cache = Path.home() / '.cache'
    name = digest(json.dumps([str(root), str(output)]).encode())
    return cache / 'knot' / 'library' / (name + '.json')


def markup_signature() -> str | None:
    pandoc = shutil.which('pandoc')
    converter = None
    if pandoc:
        try:
            with Path(pandoc).open('rb') as stream:
                converter = hashlib.file_digest(stream, 'sha256').hexdigest()
        except OSError:
            # Execute-only converter installations can still render a fresh snapshot.
            return None
    renderer = Path(__file__).with_name('markup.py')
    return digest(json.dumps([digest(renderer.read_bytes()), converter, sys.version]).encode())


def export_key(shell: str, markup: str, signature: str, search: str, record: str | None) -> str:
    # Include local source edits as well as installed releases. The rendered shell
    # already covers the resolved palette, HTML, CSS, scripts and audited vendor assets.
    package = Path(__file__).resolve().parents[1]
    code = [
        (str(path.relative_to(package)), digest(path.read_bytes()))
        for path in sorted(package.rglob('*'))
        if path.suffix in {'.py', '.ttl'}
    ]
    return digest(
        json.dumps(
            [code, version('pyoxigraph'), digest(shell.encode()), markup, signature, search, record]
        ).encode()
    )


def previous_export(receipt: Path, output: Path, markup: str) -> tuple[str | None, dict[str, Any]]:
    try:
        info = json.loads(receipt.read_bytes())
        if not isinstance(info, dict) or info.get('markup') != markup:
            return None, {}
        html = output.read_bytes()
        if digest(html) != info.get('html'):
            return None, {}
        # Only parse output whose complete bytes match our private publication receipt.
        payload = html.split(b'<script id="library-data" type="application/json">', 1)[1]
        model = json.loads(payload.split(b'</script>', 1)[0])
        model.pop('palette')
        return info['key'], model
    except (OSError, ValueError, IndexError, KeyError):
        return None, {}


def remember(receipt: Path, key: str, markup: str, html: bytes) -> None:
    try:
        atomic_json(receipt, {'key': key, 'markup': markup, 'html': digest(html)})
    except OSError:
        # Export destinations can be writable even when the user's cache is read-only.
        pass
