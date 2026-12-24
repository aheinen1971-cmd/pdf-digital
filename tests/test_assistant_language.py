"""Offline regression checks for the Beta language prompts; no model required."""
from shared_ai import LANGS, language_guidance, payload


for lang in LANGS:
    for task in ("ask", "summary", "explain"):
        source = "The blue rose in the garden has the identification number 7384."
        request = payload(dict(lang=lang, task=task, text=source,
                               question="Which flower?" if task == "ask" else ""))
        system, user = request["messages"]
        assert source in user["content"]
        assert "7384" not in system["content"]
        if lang in ("ar", "el"):
            assert request["temperature"] == 0
            assert ("الوردة" if lang == "ar" else "το τριαντάφυλλο") in system["content"]
        else:
            assert request["temperature"] == 0  # Deterministic generation for every supported language.
            assert language_guidance(lang, source) == ""

for lang in ("ar", "el"):
    for source in ("The garden temperature rose by 4 degrees.",
                   "The price of the garden table rose from 12 to 15 euros.",
                   "The cost of flowers rose 15 percent.", "Rose Miller bought flowers.",
                   "They rose early.", "A rosemary plant in the garden."):
        assert "rose =" not in language_guidance(lang, source)
    for source in ("A yellow rose.", "The garden has three roses.", "The rose is red."):
        assert "rose =" in language_guidance(lang, source)
    lily = language_guidance(lang, "The garden has white lilies.")
    assert "lily =" in lily and "rose =" not in lily
    assert "tulip =" in language_guidance(lang, "The yellow tulip.")
    assert "rose =" not in language_guidance(lang, "The blue folder is not in room 18.")
assert "ο φάκελος" in language_guidance("el", "The folder")
assert "المجلد" in language_guidance("ar", "The folder")
assert "الفاتورة" in language_guidance("ar", "The invoice is unpaid.")
assert "το τιμολόγιο" in language_guidance("el", "The invoice is unpaid.")
print("PASS: localized prompts in 20 languages, names, verbs, flower and document terms")
