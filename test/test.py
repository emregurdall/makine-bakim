"""Sahte Telegram ve sahte saatle uçtan uca testler.  python test/test.py"""
import datetime as dt
import os
import re
import sys
import tempfile

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)
os.environ["VERI_KLASORU"] = tempfile.mkdtemp()
from bakim import bot as B, hesap, telegram  # noqa: E402
from bakim.plan import MAKINE, MAKINELER  # noqa: E402

GIDEN = []


def sahte(token, yontem, _sure=30, **p):
    if yontem in ("sendMessage", "editMessageText"):
        kl = (p.get("reply_markup") or {})
        for ad in ("inline_keyboard", "keyboard"):
            for s in kl.get(ad, []):
                assert 1 <= len(s) <= 8
                for x in s:
                    assert x["text"] and len(x.get("callback_data", "").encode()) <= 64, x
        assert len(p["text"]) <= 4096
        acik = []  # HTML etiketleri dengeli mi
        for kapa, ad in re.findall(r"<(/?)(\w+)>", p["text"]):
            acik.pop() if kapa else acik.append(ad)
        assert not acik, p["text"]
        GIDEN.append((p["text"], kl.get("inline_keyboard", [])))
    return True


gercek_cagir = telegram.cagir
telegram.cagir = sahte


class TBot(B.Bot):
    an = dt.datetime(2026, 12, 30, 14, 0, tzinfo=B.TZ)

    def simdi(self):
        return self.an


def yeni():
    for f in os.listdir(B.VERI):
        os.remove(os.path.join(B.VERI, f))
    GIDEN.clear()
    b = TBot("123:ABC", depo=False)
    yazdir(b, "/start")
    return b


def yazdir(b, metin, cid=77):
    n = len(GIDEN)
    b.isle({"message": {"text": metin, "chat": {"id": cid, "type": "private"}}})
    return "\n".join(x[0] for x in GIDEN[n:])


def bas(b, veri, cid=77):
    n = len(GIDEN)
    b.isle({"callback_query": {"id": "1", "data": veri, "message": {"message_id": 5, "chat": {"id": cid}}}})
    return "\n".join(x[0] for x in GIDEN[n:])


def dugme(parca):
    """Son mesajda metni `parca` içeren düğmenin verisi"""
    for s in GIDEN[-1][1]:
        for x in s:
            if parca in x["text"]:
                return x["callback_data"]
    raise AssertionError(f"{parca!r} düğmesi yok: {GIDEN[-1]}")


def gun(b, y, a, g, saat=10):
    b.an = dt.datetime(y, a, g, saat, 5, tzinfo=B.TZ)
    b.gunluk_tekrar = 0
    n = len(GIDEN)
    b.gunluk()
    return [x[0] for x in GIDEN[n:]]


def durum(b, mid, is_):
    x = next(i for i in MAKINE[mid]["isler"] if i["id"] == is_)
    return hesap.is_durumu(b.kayit, mid, x, b.bugun())


def test_cozumler():
    s = telegram.sayi_coz
    assert (s("4.512"), s("4512"), s("4.512,5"), s("185 000 km"), s("4512 saat"), s("4512,5")) == (4512, 4512, 4512.5, 185000, 4512, 4512.5)
    assert s("abc") is None and s("-5") is None and s("12 ay") is None
    t, b = telegram.tarih_coz, dt.date(2026, 12, 30)
    assert t("dün", b) == dt.date(2026, 12, 29) and t("15.10", b) == dt.date(2026, 10, 15) and t("Ekim 2026", b) == dt.date(2026, 10, 1)
    assert t("15 ağustos", b) == dt.date(2026, 8, 15) and t("10.2026", b) == dt.date(2026, 10, 1) and t("4 ay önce", b).month in (8, 9)
    assert t("31.02.2026", b) is None and t("5.1.2027", b) is None and t("merhaba", b) is None and t("15.10.25", b) == dt.date(2025, 10, 15)
    assert t("5.1", dt.date(2026, 12, 30)) == dt.date(2026, 1, 5) and t("30.12", dt.date(2027, 1, 5)) == dt.date(2026, 12, 30)


def test_baglanti_kopmasi():
    import requests
    telegram.BEKLE, asil, n = 0, requests.post, []

    class Cevap:
        def json(self):
            return {"ok": True, "result": 5}

    def post(*a, **k):
        n.append(1)
        if len(n) < 3:
            raise requests.ConnectionError("https://api.telegram.org/bot123:GIZLI/x")
        return Cevap()
    requests.post = post
    try:
        assert gercek_cagir("123:GIZLI", "sendMessage", chat_id=1) == 5 and len(n) == 3
        requests.post = lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("bot123:GIZLI"))
        try:
            gercek_cagir("123:GIZLI", "sendMessage")
            raise AssertionError
        except RuntimeError as e:
            assert "GIZLI" not in str(e)
    finally:
        requests.post = asil


def test_sahip():
    b = yeni()
    assert "14 makinenin" in GIDEN[0][0]
    assert "77" not in str(b.durum["sahip"]) or b.sahip_coz() == 77
    assert TBot("123:ABC", depo=False).chat_id == 77 and TBot("999:X", depo=False).chat_id is None
    assert yazdir(b, "📋 Durum", cid=5) == "" and bas(b, "d", cid=5) == ""


def test_saat():
    b = yeni()
    bas(b, "s:jcb")
    m = yazdir(b, "4.500")
    assert "4.500 sa kaydedildi" in m, m
    assert "Sıradaki" in str(GIDEN[-1][1])
    b.an += dt.timedelta(days=30)
    assert "Son kayıt: 4.500 sa" in bas(b, "s:jcb")
    bas(b, dugme("+100"))
    assert hesap.son_okuma(b.kayit, "jcb")[1] == 4600
    assert "4.620 sa kaydedildi" in yazdir(b, "jcb 4620")  # aynı gün düzeltme
    b.an += dt.timedelta(days=5)
    assert "düşük" in yazdir(b, "jcb 462")
    bas(b, dugme("sıfırlandı"))
    assert hesap.son_okuma(b.kayit, "jcb")[1] == 462 and hesap.okumalar(b.kayit, "jcb")[-1][1] == 4620
    assert "çok büyük" in yazdir(b, "jcb 9000")
    assert hesap.son_okuma(b.kayit, "jcb")[1] == 462
    yazdir(b, "4900")
    bas(b, dugme("Steyr"))
    assert hesap.son_okuma(b.kayit, "steyr")[1] == 4900
    b.an += dt.timedelta(days=2)
    yazdir(b, "steyr 4100")
    bas(b, dugme("Önceki kayıt yanlış"))
    assert hesap.okumalar(b.kayit, "steyr") == [(b.bugun(), 4100)]


def test_bakim():
    b = yeni()
    yazdir(b, "jcb 4500")
    bas(b, "b:jcb")
    bas(b, dugme("Motor yağı"))
    bas(b, dugme("Yakıt filtreleri"))
    bas(b, dugme("Devam (2 iş)"))
    bas(b, dugme("Bugün"))
    m = bas(b, dugme("4.500"))
    assert "bakımı kaydedildi" in m and "500 sa sonra ya da en geç 30 Haziran 2027" in m, m
    assert durum(b, "jcb", "motor")["durum"] == "iyi" and durum(b, "jcb", "hid")["durum"] == "bilinmiyor"
    bas(b, dugme("Geri al"))
    assert not b.kayit["bakim"] and durum(b, "jcb", "motor")["durum"] == "bilinmiyor"
    # geçmiş tarih, sayaç yazılarak
    bas(b, "bd:jcb:1")
    assert "anlayamadım" in yazdir(b, "falan")
    yazdir(b, "4 ay önce")
    assert "uyuşmuyor" in yazdir(b, "4700") and not b.kayit["bakim"]
    yazdir(b, "4100")
    d = durum(b, "jcb", "motor")
    assert d["kalan_s"] == 100 and d["neden"] == "sayac" and d["bitis"] == "2027-01-30", d  # 400 saat / 122 gün hızıyla
    # tarih ve sayaç bilinmiyor
    bas(b, "b:steyr:1"); bas(b, "bt:steyr:1"); bas(b, dugme("6 ay önce")); bas(b, dugme("Bilmiyorum"))
    d = durum(b, "steyr", "motor")
    assert d["kalan_s"] is None and d["durum"] == "iyi" and d["kalan_gun"] > 150
    # bozuk sayaç: sayaç sorulmaz
    bas(b, "mc:f54c")
    assert "sayaç bilinmiyor" in bas(b, "bv:f54c:1:261230")
    # geçmişten silme
    bas(b, "mg:f54c"); bas(b, dugme("🗑 1"))
    assert not [x for x in b.kayit["bakim"] if x["m"] == "f54c"]


def test_ayarlar():
    b = yeni()
    assert durum(b, "jd6215", "motor")["s"] == 500 and durum(b, "jd6115", "motor")["s"] == 250
    bas(b, "mo:jd6215:plus50"); bas(b, "mo:jd6115:plus50")
    assert durum(b, "jd6215", "motor")["s"] == 750 and durum(b, "jd6115", "motor")["s"] == 500
    bas(b, "ma:krone:0"); bas(b, "mi:krone:0:s"); bas(b, dugme("400 sa"))
    assert durum(b, "krone", "motor")["s"] == 400 and durum(b, "krone", "motor")["elle"]
    bas(b, "mi:krone:0:a"); yazdir(b, "18 ay")
    assert durum(b, "krone", "motor")["ay"] == 18
    bas(b, dugme("Plandaki"))
    assert durum(b, "krone", "motor")["s"] == 500
    bas(b, "mi:steyr:0:n"); yazdir(b, "Mann W 940 <12 L>")
    assert "Mann W 940 &lt;12 L&gt;" in yazdir(b, "🛒 Alışveriş listesi")
    n = next(k for k, x in enumerate(MAKINE["f8066"]["isler"]) if x["id"] == "aks")
    bas(b, f"mi:f8066:{n}:y")
    assert "aks" not in {x["id"] for x in hesap.isler(b.kayit, "f8066")}
    bas(b, f"mi:f8066:{n}:y")
    assert "aks" in {x["id"] for x in hesap.isler(b.kayit, "f8066")}


def test_krone_mevsim():
    b = yeni()
    k = b.kayit
    for t, v in (("2026-02-28", 1000), ("2026-04-30", 1122), ("2026-06-30", 1122), ("2026-08-31", 1308)):
        k["sayac"].append({"id": t, "m": "krone", "t": t, "v": v, "ofs": 0})
    h = hesap.hiz(k, "krone")
    assert abs(h - 308 / 123) < 0.01, h
    assert hesap.simdiki(k, "krone", dt.date(2026, 12, 30)) == (1308, False)  # sezon dışında artmaz
    k["bakim"].append({"id": "x", "m": "krone", "isler": ["motor"], "t": "2026-08-31", "v": 1200, "ofs": 0})
    d = durum(b, "krone", "motor")
    assert d["kalan_s"] == 392 and d["bitis"] == "2027-08-31" or d["bitis"][:7] in ("2027-08", "2027-07"), d


def test_bildirimler():
    b = yeni()
    # her makinede her iş bir ay önce yapılmış; JCB'nin motor yağı dolmak üzere
    for m in MAKINELER:
        yazdir(b, f"{m['takma'][0]} 1000") if m["birim"] == "sa" else yazdir(b, f"{m['takma'][0]} 100000")
        b.bakim_kaydet(m["id"], [x["id"] for x in m["isler"]], dt.date(2026, 12, 30), None)
    assert gun(b, 2026, 12, 31) == []
    assert gun(b, 2027, 1, 1, 8) == []  # saat 10'dan önce mesaj yok
    m = gun(b, 2027, 1, 1)
    assert len(m) == 2 and "Ocak 2027 bakım özeti" in m[0] and "Saatleri güncelleyelim" in m[1], m
    assert "bakım görünmüyor" in m[0]
    assert gun(b, 2027, 1, 1) == []  # aynı gün ikinci kez yok
    m = gun(b, 2027, 1, 5)
    assert len(m) == 1 and "güncellenmedi" in m[0], m
    b.an = dt.datetime(2027, 1, 20, 12, tzinfo=B.TZ)
    yazdir(b, "jcb 1300")  # 21 günde 300 saat: 200 saat kaldı, ~14 gün
    m = gun(b, 2027, 1, 21)
    assert len(m) == 1 and "Bakım zamanı" in m[0] and "Motor yağı" in m[0] and "tahminen" in m[0], m
    assert gun(b, 2027, 1, 22) == []  # aynı uyarı tekrarlanmaz
    m = gun(b, 2027, 2, 1)
    assert any("Şubat 2027 bakım özeti" in x for x in m) and any("ot silajı sezonu başlıyor" in x for x in m), m
    assert "JCB" in m[0]
    # gecikince haftada bir, pazartesi
    sayisi = {}
    for g in range(6, 28):
        t = dt.date(2027, 2, g)
        m = gun(b, 2027, 2, g)
        if m:
            sayisi[t] = m
    assert [t.weekday() for t in sayisi if any("hatırlatması" in x for x in sayisi[t])] and all(
        t.weekday() == 0 for t in sayisi if any("Geciken bakım hatırlatması" in x for x in sayisi[t])), sayisi.keys()
    # bakım yapılınca susar
    b.an = dt.datetime(2027, 2, 28, 12, tzinfo=B.TZ)
    yazdir(b, "jcb 1650")
    b.bakim_kaydet("jcb", [x["id"] for x in MAKINE["jcb"]["isler"]], b.bugun(), 1650)
    m = gun(b, 2027, 3, 1)
    assert "JCB" not in m[0], m[0]
    # 1 yıl boyunca hiçbir gün hata çıkmasın; sezon sonu ve mısır mesajı gelsin
    hepsi, t = [], dt.date(2027, 3, 2)
    while t < dt.date(2028, 3, 5):
        hepsi += [(t, x) for x in gun(b, t.year, t.month, t.day)]
        t += dt.timedelta(days=1)
    assert sum("mısır silajı sezonu" in x for _, x in hepsi) == 1 and sum("sezonu bitti" in x for _, x in hepsi) == 1
    assert sum("bakım özeti" in x for _, x in hepsi) == 12
    print("   yılda", len(hepsi), "otomatik mesaj (hiç bakım yapılmayan en kötü durumda)")


def test_menuler():
    b = yeni()
    for m in MAKINELER:
        for v in ("s", "b", "m", "ma", "mg"):
            assert bas(b, f"{v}:{m['id']}")
        tum = (1 << len(m["isler"])) - 1
        assert bas(b, f"b:{m['id']}:{tum:x}") and bas(b, f"bt:{m['id']}:{tum:x}")
        for n in range(len(m["isler"])):
            bas(b, f"ma:{m['id']}:{n}"); bas(b, f"mi:{m['id']}:{n}:s"); bas(b, f"mi:{m['id']}:{n}:a")
        assert telegram.norm(m["takma"][0]) and b.makine_bul(m["takma"][0] + " 1250") == (m["id"], "1250"), m["id"]
    for x in ("⏱ Saat/km gir", "🔧 Bakım yapıldı", "📋 Durum", "🛒 Alışveriş listesi", "🚜 Makineler", "/saat", "/bakim", "/durum", "/liste", "/makineler"):
        assert yazdir(b, x)
    bas(b, "av:t")
    assert "anlayamadım" in yazdir(b, "selam nasılsın")


for ad, f in list(globals().items()):
    if ad.startswith("test_"):
        f()
        print("✓", ad)
