from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent.parent / "fixtures"


@pytest.fixture
def mini_xhtml() -> bytes:
    return (FIXTURES / "mini_act.xhtml").read_bytes()
