from pathlib import Path

from compliance_copilot.ingest.manifest import (
    DocumentEntry,
    Manifest,
    read_manifest,
    sha256_file,
    verify_manifest,
    write_manifest,
)


def make_manifest(root: Path) -> Manifest:
    raw, processed = root / "data/raw/x_en.xhtml", root / "data/processed/x_en.jsonl"
    raw.parent.mkdir(parents=True)
    processed.parent.mkdir(parents=True)
    raw.write_text("raw")
    processed.write_text("processed")
    entry = DocumentEntry(
        regulation="x",
        celex="0",
        lang="en",
        source_url="https://example.test",
        raw_file="data/raw/x_en.xhtml",
        raw_sha256=sha256_file(raw),
        raw_bytes=3,
        processed_file="data/processed/x_en.jsonl",
        processed_sha256=sha256_file(processed),
        counts={"art": 1},
    )
    return Manifest(documents=[entry])


def test_sha256_matches_known_value(tmp_path: Path) -> None:
    path = tmp_path / "hello.txt"
    path.write_bytes(b"hello")

    assert sha256_file(path) == "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"


def test_manifest_round_trip_is_stable(tmp_path: Path) -> None:
    manifest = make_manifest(tmp_path)
    path = tmp_path / "manifest.json"

    write_manifest(manifest, path)
    first = path.read_bytes()
    write_manifest(read_manifest(path), path)

    assert path.read_bytes() == first  # writing twice gives identical bytes
    assert read_manifest(path) == manifest


def test_verify_passes_then_detects_changes(tmp_path: Path) -> None:
    manifest = make_manifest(tmp_path)
    assert verify_manifest(manifest, tmp_path) == []

    (tmp_path / "data/raw/x_en.xhtml").write_text("tampered")
    (tmp_path / "data/processed/x_en.jsonl").unlink()

    problems = verify_manifest(manifest, tmp_path)
    assert any("raw hash changed" in p for p in problems)
    assert any("processed file missing" in p for p in problems)
