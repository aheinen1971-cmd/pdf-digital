"""Offline multilingual evidence tests. No account or network required."""
from local_ai import Evidence
import json
from pathlib import Path
texts=json.loads(Path(__file__).resolve().parents[1].joinpath("ui_languages.json").read_bytes())
cases=[["de","Zahlung","bezahlen","Kündigung","Telefon"],["en-US","payment","pay","cancel","phone"],["fr","paiement","payer","résiliation","téléphone"],["es-ES","pago","pagar","cancelar","teléfono"],["nl","betaling","betalen","opzeggen","telefoon"],["it","pagamento","pagare","disdetta","telefono"],["pt-PT","pagamento","pagar","cancelar","telefone"],["pl","płatność","zapłacić","wypowiedzenie","telefon"],["cs","platba","zaplatit","výpověď","telefon"],["da","betaling","betale","opsigelse","telefon"],["sv-SE","betalning","betala","uppsägning","telefon"],["nb-NO","betaling","betale","oppsigelse","telefon"],["fi","maksu","maksaa","irtisanominen","puhelin"],["tr","ödeme","ödemek","fesih","telefon"],["uk","оплата","сплатити","розірвання","телефон"],["el","πληρωμή","πληρώσω","καταγγελία","τηλέφωνο"],["ja","支払い","支払","解約","電話"],["ko","지불","결제","해지","전화"],["ar","الدفع","دفع","إلغاء","هاتف"],["he","תשלום","לשלם","ביטול","טלפון"]]
assert len(cases)==20
for lang,query,related,deadline,private in cases:
    if lang!="de":
        for key in ["Frag dein PDF","Intelligente Suche","Datenschutzprüfung","Fristen","Einfache Sprache","Frage oder Suchbegriff","Nur Text prüfen – Treffer können fehlen."]:
            assert texts[lang]["KI · "+key].strip()
    for mode,phrase in [(4,related+" 2026-03-19"),(5,related),(6,private+": A."),(7,deadline+" 2026-05-01")]:
        e=Evidence(mode,query)
        e.add(1,"")
        e.add(500,phrase)
        assert e.select()==[(500,phrase)] and e.empty==1,(lang,mode)
    print("PASS",lang)
for data in ["test@example.org","+49 123 4567890","DE00 0000 0000 0000 0000 00"]:
    e=Evidence(6,"")
    e.add(2,data)
    assert e.select()==[(2,data)]
for mode in (4,5,6,7):
    e=Evidence(mode,"Zahlung")
    e.add(4,"Nur ein neutraler Testsatz.")
    assert not e.select()
e=Evidence(5,"Versicherungsnummer")
e.add(20,"Versicherungsnumer")
assert e.select()
e=Evidence(6,"")
for i in range(500):
    e.add(i+1,"mail@example.org")
assert len(e.select())==100
