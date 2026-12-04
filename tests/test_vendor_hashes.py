"""Vendored ETF modules must stay byte-identical to docs/VENDOR.md pins."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR_DOC = ROOT / "docs" / "VENDOR.md"

EXPECTED = {
    "modules/point_in_time.py": (
        "0dd586bff4268f9606538f2517c2c9c64d8f677a5d22a6a28e71d60e83b9d025"
    ),
    "modules/dynamic_beta_estimator.py": (
        "ab681e3f083f58a6faf8a02026741fb3da31884015b2ef84eb8eaf339f1458fa"
    ),
    "modules/__init__.py": (
        "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    ),
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_vendored_module_hashes_match_vendor_md():
    text = VENDOR_DOC.read_text()
    for rel, digest in EXPECTED.items():
        assert _sha256(ROOT / rel) == digest
        assert digest in text
        assert rel in text


def test_vendor_md_lists_expected_digests():
    text = VENDOR_DOC.read_text()
    found = dict(re.findall(r"`(modules/[^`]+)` → `([0-9a-f]{64})`", text))
    for rel, digest in EXPECTED.items():
        assert found.get(rel) == digest
