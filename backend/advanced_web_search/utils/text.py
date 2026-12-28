"""Text utilities: cleaning, chunking, and full-text extraction from HTML."""

from __future__ import annotations

import re
import unicodedata
from typing import Optional

_WS = re.compile(r"[ \t ]+")
_NL = re.compile(r"\n{3,}")


def clean_text(text: Optional[str]) -> str:
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _WS.sub(" ", text)
    text = _NL.sub("\n\n", text)
    return text.strip()


def truncate(text: Optional[str], limit: int = 2000) -> str:
    t = clean_text(text)
    return t if len(t) <= limit else t[:limit].rsplit(" ", 1)[0] + "…"


def chunk_text(text: str, *, max_chars: int = 1200, overlap: int = 150) -> list[str]:
    """Paragraph-aware sliding chunks for embedding."""
    text = clean_text(text)
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[str] = []
    buf = ""
    for p in paras:
        if len(buf) + len(p) + 2 <= max_chars:
            buf = f"{buf}\n\n{p}" if buf else p
        else:
            if buf:
                chunks.append(buf)
            if len(p) <= max_chars:
                buf = p
            else:
                # hard-split an over-long paragraph
                start = 0
                while start < len(p):
                    chunks.append(p[start:start + max_chars])
                    start += max_chars - overlap
                buf = ""
    if buf:
        chunks.append(buf)
    return chunks


def extract_main_text(html: str, url: Optional[str] = None) -> str:
    """Best-effort article extraction. Tries trafilatura, falls back to selectolax."""
    if not html:
        return ""
    try:
        import trafilatura

        extracted = trafilatura.extract(
            html, url=url, include_comments=False, include_tables=False, favor_recall=True
        )
        if extracted and len(extracted) > 200:
            return clean_text(extracted)
    except Exception:
        pass
    try:
        from selectolax.parser import HTMLParser

        tree = HTMLParser(html)
        for tag in tree.css("script, style, nav, header, footer, aside"):
            tag.decompose()
        body = tree.body
        return clean_text(body.text(separator="\n") if body else "")
    except Exception:
        return ""


# --------------------------------------------------------------------------- #
# Language detection
# --------------------------------------------------------------------------- #

# Function words plus the words research questions are made of. Written without
# diacritics, because the text is folded before the lookup.
_LANGUAGE_WORDS: dict[str, frozenset[str]] = {
    lang: frozenset(words.split())
    for lang, words in {
        "tr": "ve veya ile icin bir bu su o ne nedir neden nicin nasil nasildir hangi hangisi hangileri "
              "kim kimdir kac mi midir mu mudur var yok olan olarak gibi kadar daha en cok az ama "
              "ancak gore sonra once arasinda arasindaki uzerinde uzerindeki uzerine etkisi etkileri "
              "fark farki farklar farklari yapay zeka kripto para deprem hava "
              "turkiye turkiyede avrupa dunya guncel son yeni yontem yontemleri "
              "tedavi tedavisi egitim egitimde saglik ekonomi iklim degisikligi "
              "neler nelerdir nerede kullanimi kullanilir kullanilan calisma calismalar ilgili karsi",
        "en": "the of and or to in on for with by from at as is are was were be been does do did how "
              "what why which who when where whether can could should would between about into than "
              "that this these those it its their there effect effects impact versus vs best most "
              "use used using latest current difference compare",
        "de": "der die das und oder ist sind war wie was warum welche welcher welches wer wo wann ein "
              "eine einer eines einem einen fur mit von vom zu zum zur in im an am auf aus bei nach "
              "uber nicht auch den dem des sich wird werden kann konnen zwischen auswirkung auswirkungen "
              "einfluss gibt es unterschied durch deutschland",
        "fr": "le la les un une des du de et ou est sont que qui quoi quel quelle quels quelles "
              "comment pourquoi dans sur pour avec par au aux ce cette ces entre plus ne pas leur "
              "effets effet impact son ses difference sante",
        "es": "el la los las un una unos unas de del y o es son que como por para con en se su sus "
              "cual cuales cuando donde quien entre mas efecto efectos impacto sobre segun al lo "
              "diferencia salud",
        "it": "in il lo la gli le un uno una di del della dei delle e o sono che come perche per con in "
              "su tra fra quale quali quando dove chi effetti effetto impatto sulla sul nel nella",
        "pt": "o a os as um uma de do da dos das e ou sao que como por para com em no na nos nas qual "
              "quais quando onde quem entre mais efeitos efeito impacto sobre ao pelo pela",
        "nl": "in de het een en of is zijn wat hoe waarom welke wie waar wanneer van voor met op te bij "
              "naar tussen niet ook dat die deze worden wordt kunnen gevolgen",
    }.items()
}
# Letters that point at one language (strong) or are shared by a few (weak).
_LETTERS_STRONG = {"tr": "ğış", "de": "ßä", "es": "ñ¿¡", "pt": "ãõ", "fr": "œùêè"}
_LETTERS_WEAK = {
    "tr": "çöü", "de": "öü", "fr": "éàçîôû", "es": "áéíóú", "pt": "áéíóúçê", "it": "àèìòù",
}
# Turkish is agglutinative: a short query often has no function word at all but
# carries several of these endings.
_TR_ENDING = re.compile(
    r"\w{2,}(?:lar(?:i|in|da|dan|inin|inda|a)|ler(?:i|in|de|den|inin|inde|e)|"
    r"iyor(?:lar|du|mu)?|m[ae]kted[iu]r|"
    r"[iu]l[iu]r|[iu]n[iu]r|[iu]nda(?:ki)?|[iu]nde(?:ki)?|s[iu]nin|dir|tir|l[iu]g[iu]|m[ae]si|m[ae]k)$"
)
_FOLD = str.maketrans({"\u0131": "i", "\u0130": "i", "\u00df": "ss", "\u0153": "oe"})
# The bare plural is weaker evidence: "similar", "solar", "Keller".
_TR_PLURAL = re.compile(r"\w{2,}l[ae]r")
_LETTER_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)


def fold_text(text: str) -> str:
    """Lowercase and drop diacritics, including the Turkish dotless i."""
    decomposed = unicodedata.normalize("NFKD", text.translate(_FOLD).lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def join_texts(abstract: Optional[str], full_text: Optional[str]) -> str:
    """Abstract and full text of a source, without repeating an abstract the text has."""
    abstract, full_text = clean_text(abstract), clean_text(full_text)
    start = " ".join(abstract.split())[:80]
    if start and start in " ".join(full_text.split()):
        abstract = ""
    return "\n\n".join(t for t in (abstract, full_text) if t)


def _script_language(sample: str) -> Optional[str]:
    counts = {"zh": 0, "ru": 0, "ar": 0}
    letters = 0
    for ch in sample:
        if not ch.isalpha():
            continue
        letters += 1
        if "\u4e00" <= ch <= "\u9fff":
            counts["zh"] += 1
        elif "\u0400" <= ch <= "\u04ff":
            counts["ru"] += 1
        elif "\u0600" <= ch <= "\u06ff":
            counts["ar"] += 1
    best = max(counts, key=lambda k: counts[k])
    # A CJK character stands for a whole word, so a smaller share is enough.
    needed = 0.2 if best == "zh" else 0.4
    return best if letters and counts[best] / letters >= needed else None


def detect_language(text: Optional[str]) -> str:
    """Guess the language of a query or a text from common words and letters.

    Returns an ISO code (tr, en, de, fr, es, it, pt, nl, ru, ar, zh), "auto" for
    empty input, and "en" when nothing points anywhere.
    """
    if not text or not text.strip():
        return "auto"
    sample = text[:2000]
    by_script = _script_language(sample)
    if by_script:
        return by_script

    words = _LETTER_WORD.findall(fold_text(sample))
    if not words:
        return "en"
    scores = {
        lang: 2.0 * sum(1 for w in words if w in vocabulary)
        for lang, vocabulary in _LANGUAGE_WORDS.items()
    }
    scores["tr"] += 2.0 * sum(1 for w in words if _TR_ENDING.fullmatch(w))
    scores["tr"] += sum(1 for w in words if _TR_PLURAL.fullmatch(w))

    # Capped: a single name (Atat\u00fcrk, M\u00fcller) must not outvote the sentence around it.
    for table, weight, cap in ((_LETTERS_STRONG, 2.0, 6.0), (_LETTERS_WEAK, 0.5, 2.0)):
        for lang, letters in table.items():
            scores[lang] += min(cap, weight * sum(1 for ch in sample.lower() if ch in letters))

    best = max(scores, key=lambda k: scores[k])
    if scores[best] <= 1.5 or scores[best] <= scores["en"]:
        return "en"
    return best
