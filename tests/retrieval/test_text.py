from compliance_copilot.retrieval.text import tokenize


def test_english_stopwords_removed_and_stemmed() -> None:
    assert tokenize("The prohibited practices", "en") == ["prohibit", "practic"]


def test_german_stemming_matches_inflections() -> None:
    assert tokenize("Hochrisiko-KI-Systeme", "de") == tokenize("Hochrisiko-KI-Systemen", "de")
    assert "die" not in tokenize("die Pflichten der Anbieter", "de")
