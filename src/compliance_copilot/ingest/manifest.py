"""Data manifest: records where every file came from and its SHA-256 hash.

The raw and processed files are not committed to git (they are large and can be
re-created). The manifest *is* committed, so anyone can re-download the corpus
and prove they have byte-for-byte the same data. This is data lineage.
"""

import hashlib
import json
from collections import Counter
from pathlib import Path

from pydantic import BaseModel

from compliance_copilot.ingest.models import Provision

SCHEMA_VERSION = 1


class DocumentEntry(BaseModel):
    """Lineage record for one regulation in one language."""

    regulation: str
    celex: str
    lang: str
    source_url: str
    raw_file: str
    raw_sha256: str
    raw_bytes: int
    processed_file: str
    processed_sha256: str
    counts: dict[str, int]


class Manifest(BaseModel):
    """All documents in the corpus. Contains no timestamps, so it only changes when data changes."""

    schema_version: int = SCHEMA_VERSION
    documents: list[DocumentEntry]


def sha256_file(path: Path) -> str:
    """Hex SHA-256 of a file, read in chunks so large files don't fill memory."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def count_kinds(provisions: list[Provision]) -> dict[str, int]:
    """Number of provisions per kind, e.g. {"art": 113, "rct": 180, "anx": 13}."""
    counts = Counter(p.kind.value for p in provisions)
    return dict(sorted(counts.items()))


def write_manifest(manifest: Manifest, path: Path) -> None:
    """Write the manifest as stable, pretty JSON (sorted, LF, trailing newline)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(manifest.model_dump(), indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def read_manifest(path: Path) -> Manifest:
    """Load a manifest written by :func:`write_manifest`."""
    return Manifest.model_validate_json(path.read_text(encoding="utf-8"))


def verify_manifest(manifest: Manifest, root: Path) -> list[str]:
    """Compare files on disk with the manifest. Returns a list of problems (empty = OK)."""
    problems: list[str] = []
    for doc in manifest.documents:
        for label, rel_path, expected in (
            ("raw", doc.raw_file, doc.raw_sha256),
            ("processed", doc.processed_file, doc.processed_sha256),
        ):
            path = root / rel_path
            if not path.exists():
                problems.append(f"{doc.regulation}/{doc.lang}: {label} file missing ({rel_path})")
            elif (actual := sha256_file(path)) != expected:
                problems.append(
                    f"{doc.regulation}/{doc.lang}: {label} hash changed "
                    f"(expected {expected[:12]}…, got {actual[:12]}…)"
                )
    return problems
