import re

from constellation.agent import InvestigationTools, TemplateInvestigator, get_investigator, get_translator
from constellation.agent.narrative import CITATION, ground
from constellation.agent.translate import (
    LANGS,
    FakeTranslator,
    glossary_fidelity,
    load_glossary,
    protect,
    restore,
    token_integrity,
)
from constellation.cli import main

SMALL_ARGS = ["--seed", "3", "--users", "36", "--days", "18", "--training-days", "8", "--episodes", "2"]


def _tools(result):
    return InvestigationTools({c.case_id: c for c in result.cases}, result.graph, result.features)


def test_template_narrative_is_grounded_and_deterministic(result):
    case = next(c for c in result.cases if c.scenario_guess == "credential_compromise")
    a = TemplateInvestigator().narrate(case, _tools(result))
    b = TemplateInvestigator().narrate(case, _tools(result))
    assert a.summary == b.summary and a.removed_sentences == 0 and not a.flags
    sentences = re.split(r"(?<=[.!?])\s+", a.summary)
    assert all(CITATION.search(s) for s in sentences)
    assert "T1078" in a.attack_techniques and a.recommended_actions
    assert all(e["query_id"].startswith("q-") for e in a.evidence)


def test_grounding_drops_uncited_and_unknown_citations():
    text = "Cited claim [q-001]. Uncited claim. Fabricated source [q-999]."
    kept, removed = ground(text, {"q-001"})
    assert kept == "Cited claim [q-001]." and removed == 2


def test_tools_return_errors_instead_of_raising(result):
    tools = _tools(result)
    res = tools.case_timeline(424242)
    assert res.status == "error" and res.query_id == "q-001"
    assert tools.blast_radius(result.cases[0].entity[1]).status == "ok"


def test_translation_protects_tokens_and_applies_glossary():
    glossary = load_glossary()
    src = ("Case 1001: impossible travel for `u-00101` from 192.0.2.7 (T1078); "
           "the service account reached a crown jewel [q-001].")
    masked, tokens = protect(src)
    assert "192.0.2.7" not in masked and restore(masked, tokens) == src
    for lang in LANGS:
        out = FakeTranslator(glossary).translate(src, lang)
        assert token_integrity(src, out) == 1.0
        assert glossary_fidelity(src, out, lang, glossary) == 1.0
    assert glossary_fidelity(src, src, "de", glossary) < 1.0


def test_factories_stay_offline_without_env(monkeypatch):
    for var in ("CONSTELLATION_LLM", "CONSTELLATION_TRANSLATE", "GOOGLE_CLOUD_PROJECT"):
        monkeypatch.delenv(var, raising=False)
    assert isinstance(get_investigator(), TemplateInvestigator)
    assert isinstance(get_translator(), FakeTranslator)
    monkeypatch.setenv("CONSTELLATION_LLM", "gemini")      # no project: still offline
    assert isinstance(get_investigator(), TemplateInvestigator)


def test_cli_generate_and_demo(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("CONSTELLATION_LLM", raising=False)
    main(["generate", *SMALL_ARGS, "--out", str(tmp_path)])
    assert (tmp_path / "raw_events.jsonl").stat().st_size > 0 and (tmp_path / "episodes.json").exists()
    main(["demo", *SMALL_ARGS, "--lang", "de"])
    out = capsys.readouterr().out
    assert "Constellation scorecard" in out and "Narrative (en)" in out and "Narrative (de)" in out
