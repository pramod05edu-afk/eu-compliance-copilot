"""Command line entry point: ``copilot-ingest {download,parse,manifest,verify,all}``."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from compliance_copilot.ingest.download import download_regulation, make_client
from compliance_copilot.ingest.manifest import (
    DocumentEntry,
    Manifest,
    count_kinds,
    read_manifest,
    sha256_file,
    verify_manifest,
    write_manifest,
)
from compliance_copilot.ingest.parse import parse_document, read_jsonl, write_jsonl
from compliance_copilot.ingest.sources import LANGUAGES, REGULATIONS


class Paths:
    """Standard file locations below the data directory."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.raw = data_dir / "raw"
        self.processed = data_dir / "processed"
        self.manifest = data_dir / "manifest.json"
        self.sources = data_dir / "raw" / "sources.txt"

    def raw_file(self, regulation: str, lang: str) -> Path:
        return self.raw / f"{regulation}_{lang}.xhtml"

    def processed_file(self, regulation: str, lang: str) -> Path:
        return self.processed / f"{regulation}_{lang}.jsonl"


def cmd_download(paths: Paths) -> int:
    lines = []
    with make_client() as client:
        for regulation in REGULATIONS:
            for lang in LANGUAGES:
                result = download_regulation(client, regulation, lang, paths.raw)
                lines.append(f"{regulation.key}\t{lang}\t{result.source_url}")
                print(f"downloaded {result.path} <- {result.source_url}")
    paths.sources.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return 0


def cmd_parse(paths: Paths) -> int:
    for regulation in REGULATIONS:
        for lang in LANGUAGES:
            provisions = parse_document(
                paths.raw_file(regulation.key, lang).read_bytes(), regulation.key, lang
            )
            out = paths.processed_file(regulation.key, lang)
            write_jsonl(provisions, out)
            print(f"parsed {out}: {count_kinds(provisions)}")
    return 0


def _source_urls(paths: Paths) -> dict[tuple[str, str], str]:
    urls: dict[tuple[str, str], str] = {}
    for line in paths.sources.read_text(encoding="utf-8").splitlines():
        regulation, lang, url = line.split("\t")
        urls[(regulation, lang)] = url
    return urls


def cmd_manifest(paths: Paths) -> int:
    urls = _source_urls(paths)
    root = paths.data_dir.parent
    entries = []
    for regulation in REGULATIONS:
        for lang in LANGUAGES:
            raw = paths.raw_file(regulation.key, lang)
            processed = paths.processed_file(regulation.key, lang)
            entries.append(
                DocumentEntry(
                    regulation=regulation.key,
                    celex=regulation.celex,
                    lang=lang,
                    source_url=urls[(regulation.key, lang)],
                    raw_file=raw.relative_to(root).as_posix(),
                    raw_sha256=sha256_file(raw),
                    raw_bytes=raw.stat().st_size,
                    processed_file=processed.relative_to(root).as_posix(),
                    processed_sha256=sha256_file(processed),
                    counts=count_kinds(read_jsonl(processed)),
                )
            )
    write_manifest(Manifest(documents=entries), paths.manifest)
    print(f"wrote {paths.manifest}")
    return 0


def check_language_parity(paths: Paths) -> list[str]:
    """Every provision id must exist in every language."""
    problems = []
    for regulation in REGULATIONS:
        ids_by_lang = {
            lang: {p.id for p in read_jsonl(paths.processed_file(regulation.key, lang))}
            for lang in LANGUAGES
        }
        all_ids = set().union(*ids_by_lang.values())
        for lang, ids in ids_by_lang.items():
            missing = sorted(all_ids - ids)
            if missing:
                problems.append(
                    f"{regulation.key}/{lang}: missing {len(missing)} ids, e.g. {missing[:3]}"
                )
    return problems


def cmd_verify(paths: Paths) -> int:
    problems = verify_manifest(read_manifest(paths.manifest), paths.data_dir.parent)
    if not problems:
        problems = check_language_parity(paths)
    for problem in problems:
        print(f"FAIL {problem}", file=sys.stderr)
    if problems:
        return 1
    print("OK: all hashes match the manifest and every provision exists in every language")
    return 0


def cmd_all(paths: Paths) -> int:
    return cmd_download(paths) or cmd_parse(paths) or cmd_manifest(paths)


COMMANDS = {
    "download": cmd_download,
    "parse": cmd_parse,
    "manifest": cmd_manifest,
    "verify": cmd_verify,
    "all": cmd_all,
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="copilot-ingest", description=__doc__)
    parser.add_argument("command", choices=sorted(COMMANDS))
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args(argv)
    return COMMANDS[args.command](Paths(args.data_dir))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
