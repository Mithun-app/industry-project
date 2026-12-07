from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.assistant import answer_question, search_documents


def test_pump_question_returns_manual_evidence():
    hits = search_documents("How do I replace the mechanical seal on Pump P-101?")
    assert hits
    assert any(hit.chunk.metadata.source == "pump_p101_manual.txt" for hit in hits)


def test_out_of_scope_question_has_no_evidence():
    hits = search_documents("What is the weather on Mars today?")
    assert hits == []


def test_safety_question_includes_a_safety_source():
    import asyncio

    result = asyncio.run(answer_question("How do I isolate a high voltage motor?") )
    assert result["safety_warnings"]
    assert any("sop" in item["source"].lower() for item in result["safety_warnings"])


def test_numbered_sop_steps_keep_the_section_heading():
    hits = search_documents("high voltage motor isolation detector phases zero volts")
    assert hits
    assert any(hit.chunk.metadata.section == "ISOLATION STEPS" for hit in hits)


def test_pump_maintenance_question_includes_safety_citation():
    import asyncio

    result = asyncio.run(answer_question("How do I replace the mechanical seal on Pump P-101?"))
    assert result["safety_warnings"]
    assert any(item["section"] == "Safety precautions" for item in result["safety_warnings"])
