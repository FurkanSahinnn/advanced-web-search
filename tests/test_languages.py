"""Language detection on the kind of text people type into a search box."""

from __future__ import annotations

import pytest

from advanced_web_search.utils.text import detect_language, fold_text, join_texts

CASES = {
    "tr": [
        "yapay zeka egitimde nasil kullanilir", "Yapay zeka eğitimde nasıl kullanılır?",
        "kripto para", "deprem riski istanbul", "Türkiye'de enflasyonun nedenleri",
        "uzaktan calismanin verimlilige etkisi", "aralikli oruc saglikli mi",
        "iklim değişikliği tarımı nasıl etkiliyor", "KOBİ'lerde bulut bilişim",
        "diyabet tedavisinde yeni yontemler", "GPT-5 vs Claude hangisi daha iyi",
        "YAPAY ZEKÂ NEDİR",
    ],
    "en": [
        "How does AI affect education?", "climate change agriculture", "CRISPR",
        "What did Atatürk change in Turkey?", "Zürich housing market", "best laptops 2026",
        "similar inventions in solar power", "Is TikTok harmful to teens",
        "cholera outbreak declare", "Kafka on Kubernetes",
    ],
    "de": [
        "Wie wirkt sich KI auf die Bildung aus?", "Auswirkungen des Klimawandels",
        "kuenstliche Intelligenz in der Medizin", "Wärmepumpe Kosten 2026",
    ],
    "fr": [
        "Quels sont les effets du jeûne intermittent ?", "comment fonctionne la blockchain",
        "intelligence artificielle dans la santé",
    ],
    "es": ["¿Cómo afecta la IA a la educación?", "efectos del ayuno intermitente en la salud"],
    "it": ["quali sono gli effetti del digiuno"],
    "ru": ["влияние ИИ на образование"],
    "ar": ["تأثير الذكاء الاصطناعي على التعليم"],
    "zh": ["人工智能对教育的影响", "GPT 对教育的影响"],
}


@pytest.mark.parametrize("lang, text", [(k, t) for k, texts in CASES.items() for t in texts])
def test_detect_language(lang, text):
    assert detect_language(text) == lang


@pytest.mark.parametrize("text", ["", None, "   "])
def test_nothing_to_detect(text):
    assert detect_language(text) == "auto"


@pytest.mark.parametrize("text", ["2026", "???", "xyzzy"])
def test_undecided_is_english(text):
    assert detect_language(text) == "en"


def test_fold_text():
    assert fold_text("ISPARTA Iğdır Çağrı Straße") == "isparta igdir cagri strasse"


def test_join_texts_does_not_repeat_the_abstract():
    assert join_texts("A b c.", "Intro. A b\nc. More.") == "Intro. A b\nc. More."
    assert join_texts("Abstract.", "Body.") == "Abstract.\n\nBody."
    assert join_texts(None, "Body.") == "Body." and join_texts("A.", None) == "A."
