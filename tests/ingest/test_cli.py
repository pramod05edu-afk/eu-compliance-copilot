from pathlib import Path

import pytest

from compliance_copilot.ingest import cli
from compliance_copilot.ingest.download import Downloaded
from compliance_copilot.ingest.sources import LANGUAGES, REGULATIONS, Regulation


@pytest.fixture
def data_dir(tmp_path: Path, mini_xhtml: bytes, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Fake 'download' that copies the mini fixture instead of calling the EU API."""

    def fake_download(
        _client: object, regulation: Regulation, lang: str, raw_dir: Path
    ) -> Downloaded:
        raw_dir.mkdir(parents=True, exist_ok=True)
        path = raw_dir / f"{regulation.key}_{lang}.xhtml"
        path.write_bytes(mini_xhtml)
        return Downloaded(path=path, source_url=f"https://example.test/{regulation.key}/{lang}")

    monkeypatch.setattr(cli, "download_regulation", fake_download)
    return tmp_path / "data"


def test_all_then_verify_succeeds(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["all", "--data-dir", str(data_dir)]) == 0
    assert cli.main(["verify", "--data-dir", str(data_dir)]) == 0

    assert "OK" in capsys.readouterr().out
    manifest = (data_dir / "manifest.json").read_text()
    assert manifest.count('"regulation"') == len(REGULATIONS) * len(LANGUAGES)


def test_verify_fails_when_processed_file_changes(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cli.main(["all", "--data-dir", str(data_dir)])
    (data_dir / "processed" / "ai_act_en.jsonl").write_text("{}\n")

    assert cli.main(["verify", "--data-dir", str(data_dir)]) == 1
    assert "processed hash changed" in capsys.readouterr().err


def test_parity_check_reports_missing_language(data_dir: Path) -> None:
    cli.main(["all", "--data-dir", str(data_dir)])
    paths = cli.Paths(data_dir)
    english = paths.processed_file("cra", "en")
    lines = english.read_text().splitlines()
    english.write_text("\n".join(lines[1:]) + "\n")  # drop one provision from English

    problems = cli.check_language_parity(paths)

    assert problems and problems[0].startswith("cra/en: missing 1 ids")
