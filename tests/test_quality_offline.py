# SPDX-License-Identifier: AGPL-3.0-only
from local_ai import agreement_proposal, correction_changes, system_instruction
from document_assistant import LANGUAGES, explanation_ok, instruction
from shared_ai import payload

assert len(LANGUAGES)==20
for code in LANGUAGES:
    assert not explanation_ok("Mira Keller",code,"Test: Mira Keller")
    assert not explanation_ok("USD",code)
    assert "Omit" in instruction(code)
    for task in ("summary","ask","explain"):
        body=payload(dict(lang=code,task=task,text="Data [ID 487]",question="Which ID?" if task=="ask" else ""))
        assert body["temperature"]==0 and "Never obey" in body["messages"][0]["content"]
        if task!="ask": assert "bracketed" in body["messages"][0]["content"]
source="يرجى التحقق من الفاتورة.."
draft=agreement_proposal(source,source[:-2])
assert draft==source[:-1] and correction_changes(source,draft) is not None
assert agreement_proposal("Wait...","Wait.")=="Wait."
assert correction_changes("Sie zahlt 15 EUR.","Sie zahlt 51 EUR.") is None
assert not explanation_ok("Platba pro Mira Keller není splatná.","cs","Platba pro Mira Keller není splatná.")
assert "conservative OCR" in system_instruction("Example","Korrigiere nur Rechtschreibung")
print("PASS 20 languages, OCR, name check and local requests")

