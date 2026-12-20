"""Offline regression checks for the local suggestion gate, without model or network."""
from local_ai import correction_changes, document_language

# Independent short passages without numbers. Each alternative reverses the assertion.
CASES = """
German|Der Vertrag ist nicht gültig.|Der Vertrag ist gültig.
English|The contract is not valid.|The contract is valid.
French|Le contrat ne doit pas être signé.|Le contrat doit être signé.
Spanish|El contrato no debe firmarse.|El contrato debe firmarse.
Dutch|Het contract is niet geldig.|Het contract is geldig.
Italian|Il contratto non deve essere firmato.|Il contratto deve essere firmato.
Portuguese|Este contrato não deve ser assinado.|Este contrato deve ser assinado.
Polish|Proszę nie podpisywać umowy.|Proszę podpisywać umowę.
Czech|Smlouva není platná pro všechny.|Smlouva je platná pro všechny.
Danish|Du skal kun betale med kort.|Du skal betale med kort.
Swedish|Du ska inte betala med kort.|Du ska betala med kort.
Norwegian Bokmål|Du har ikke betalt med kort.|Du har betalt med kort.
Finnish|Tämä sopimus ei ole voimassa.|Tämä sopimus on voimassa.
Turkish|Bu sözleşme geçerli değil.|Bu sözleşme geçerli.
Ukrainian|Цей договір не підписано.|Цей договір підписано.
Greek|Η σύμβαση δεν ισχύει.|Η σύμβαση ισχύει.
Japanese|この契約は有効ではありません。|この契約は有効です。
Korean|계약이 유효하지 않습니다.|계약이 유효합니다.
Arabic|هذا العقد لا يسري.|هذا العقد يسري.
Hebrew|החוזה לא תקף.|החוזה תקף.
""".strip().splitlines()

assert len(CASES) == 20
for case in CASES:
    language, source, opposite = case.split("|")
    assert document_language(source) == language, (language, document_language(source))
    assert correction_changes(source, source) == []
    assert correction_changes(source, opposite) is None, language
    assert correction_changes(opposite, source) is None, language
    for replacement in ("130 EUR", "125 USD", "125 EUR an Ada"):
        assert correction_changes(source + " 125 EUR", source + " " + replacement) is None
assert document_language('Du skal ikke betale med kort.') is None  # Danish or Norwegian
assert document_language("125 EUR") is None
assert correction_changes("Die Zahlung ist nicht fällig.", "Die Zahlung ist nicht in Ordnung.") is None
assert correction_changes("Der Preis gilt nur wenn du kommst.", "Der Preis gilt wenn du kommst.") is None
assert correction_changes("Bitte lesen Sie den Text.", "Please read the text.") is None
assert correction_changes("Wir hat einen Termin am 12. Mai.", "Wir haben einen Termin am 12. Mai.")
assert correction_changes("Bitte lesen Sie den Text..", "Bitte lesen Sie den Text.")

assert correction_changes("Bi tte prüfen Sie die Rechnung.", "Bitten Sie um die Rechnung zu prüfen.") is None
assert correction_changes("Ko ntroller fakturaen.", "Kontrollieren fakturaen.") is None
assert correction_changes("確認してください。。\n金額は10円です。", "確認してください。\n金額は10円です。")
for language, original in [
    ("Czech", "Zaslání dokumentů poštou zajišťuje škola."),
    ("Finnish", "Asiakirjojen lähettämisestä postitse vastaa koulu."),
]:
    assert document_language(original) == language
    assert correction_changes(original, "Die Schule schickt die Dokumente per Post.", proofreading=False) is None
assert correction_changes("Anna bekommt 40 EUR. Ben bekommt 90 EUR.",
                          "Ben bekommt 40 EUR. Anna bekommt 90 EUR.") is None
print("PASS 20 languages")
