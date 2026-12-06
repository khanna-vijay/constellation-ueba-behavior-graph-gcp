"""Narrative translation with protected tokens and a security glossary (§10.6).

``FakeTranslator`` is deterministic and offline: it applies the glossary and tags
the language, which is enough to test token protection and glossary fidelity.
``CloudTranslator`` calls Cloud Translation (Translation LLM + glossary).
"""

from __future__ import annotations

import csv
import os
import re
from pathlib import Path
from typing import Protocol

LANGS = ("ja", "ar", "es", "de")
GLOSSARY_PATH = Path(__file__).resolve().parents[2] / "config" / "glossary" / "security_terms.csv"
PROTECTED = re.compile(
    r"`[^`]+`"                                   # field names, hosts, paths in backticks
    r"|\bT\d{4}(?:\.\d{3})?\b"                   # ATT&CK technique IDs
    r"|\b(?:\d{1,3}\.){3}\d{1,3}\b"              # IPv4
    r"|\[q-\d{3}\]"                              # citations
    r"|\b(?:u|lt|sa|fs|db|etl|bld|jump|fin-app)-[\w-]+\b"   # synthetic entity ids
)


def load_glossary(path: Path = GLOSSARY_PATH) -> dict[str, dict[str, str]]:
    """{english_term: {lang: term}} from an equivalent-term-set CSV."""
    with open(path, newline="", encoding="utf-8") as f:
        return {row["en"]: {k: v for k, v in row.items() if k != "en"} for row in csv.DictReader(f)}


def protect(text: str) -> tuple[str, list[str]]:
    tokens: list[str] = []

    def sub(m: re.Match) -> str:
        tokens.append(m.group(0))
        return f"<x{len(tokens) - 1}/>"

    return PROTECTED.sub(sub, text), tokens


def restore(text: str, tokens: list[str]) -> str:
    return re.sub(r"<x(\d+)/>", lambda m: tokens[int(m.group(1))], text)


def token_integrity(source: str, translated: str) -> float:
    toks = PROTECTED.findall(source)
    return 1.0 if not toks else sum(t in translated for t in toks) / len(toks)


def glossary_fidelity(source: str, translated: str, lang: str, glossary: dict) -> float:
    """Share of glossary terms present in ``source`` whose target term appears in ``translated``."""
    present = [en for en in glossary if re.search(rf"\b{re.escape(en)}\b", source, re.I)]
    if not present:
        return 1.0
    return sum(glossary[en][lang] in translated for en in present) / len(present)


class Translator(Protocol):
    def translate(self, text: str, lang: str) -> str: ...


class FakeTranslator:
    def __init__(self, glossary: dict | None = None) -> None:
        self.glossary = glossary if glossary is not None else load_glossary()

    def translate(self, text: str, lang: str) -> str:
        masked, tokens = protect(text)
        for en in sorted(self.glossary, key=len, reverse=True):
            masked = re.sub(rf"\b{re.escape(en)}\b", self.glossary[en][lang], masked, flags=re.I)
        return f"[{lang}] " + restore(masked, tokens)


class CloudTranslator:
    """Cloud Translation v3 with a glossary in ``us-central1``. Requires ``google-cloud-translate``."""

    def __init__(self, project: str, glossary_id: str, location: str = "us-central1") -> None:
        from google.cloud import translate_v3  # optional dependency

        self.client = translate_v3.TranslationServiceClient()
        self.parent = f"projects/{project}/locations/{location}"
        self.glossary = f"{self.parent}/glossaries/{glossary_id}"
        self.model = f"{self.parent}/models/general/translation-llm"

    def translate(self, text: str, lang: str) -> str:
        from google.cloud import translate_v3

        masked, tokens = protect(text)
        resp = self.client.translate_text(request={
            "parent": self.parent, "contents": [masked], "mime_type": "text/plain",
            "source_language_code": "en", "target_language_code": lang, "model": self.model,
            "glossary_config": translate_v3.TranslateTextGlossaryConfig(glossary=self.glossary),
        })
        return restore(resp.glossary_translations[0].translated_text, tokens)


def get_translator() -> Translator:
    """Cloud Translation only when ``CONSTELLATION_TRANSLATE=cloud`` and a project are set."""
    project = os.environ.get("GOOGLE_CLOUD_PROJECT")
    if os.environ.get("CONSTELLATION_TRANSLATE") == "cloud" and project:
        return CloudTranslator(project, os.environ.get("CONSTELLATION_GLOSSARY_ID", "security-terms"))
    return FakeTranslator()
