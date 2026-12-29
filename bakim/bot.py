"""Makine bakım botu: sayaç girişi, bakım kaydı, durum, alışveriş listesi, aylık özet ve ara uyarılar.

GitHub Actions'ta sabah başlar, 20:00'ye kadar mesaj bekler. Kayıtlar docs/veri/kayitlar.json'da, hesaplanmış durum
docs/veri/durum.json'da (web sayfası bunu okur), botun kendi notları docs/veri/bot.json'da durur.

  python -m bakim.bot
"""
import datetime as dt
import hashlib
import hmac
import json
import logging
import os
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

import requests

from . import hesap, telegram
from .hesap import SIMGE, tarih
from .plan import GUVEN, MAKINE, MAKINELER, SEZON_MAKINE, SEZON_SONU_AY, SEZONLAR

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s", stream=sys.stdout)
log = logging.getLogger("bot")

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERI = os.environ.get("VERI_KLASORU") or os.path.join(KOK, "docs", "veri")
TZ = ZoneInfo("Europe/Istanbul")
SURE = 330 * 60  # en çok 5,5 saat (GitHub sınırı 6 saat); süre dolunca bot kendini yeniden başlatır
BITIS_SAAT = 20
BILDIRIM = (10, 19)  # otomatik mesajların saat aralığı
HATIRLATMA_GUNU = 5  # güncellenmeyen sayaçlar için tek hatırlatma

ANA_KLAVYE = {"keyboard": [[{"text": "⏱ Saat/km gir"}, {"text": "🔧 Bakım yapıldı"}],
                           [{"text": "📋 Durum"}, {"text": "🛒 Alışveriş listesi"}, {"text": "🚜 Makineler"}]],
              "resize_keyboard": True, "is_persistent": True}
KOMUTLAR = [("saat", "Saat/km gir"), ("bakim", "Bakım yapıldı"), ("durum", "Bütün makinelerin durumu"),
            ("liste", "Alışveriş listesi"), ("makineler", "Makine ayrıntıları ve ayarları")]
AY_ADI = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
BIRIM_ADI = {"sa": "saat", "km": "km"}
EK = {"sa": [25, 50, 100], "km": [500, 1000, 2500]}
GUNLER = [(0, "Bugün"), (1, "Dün"), (7, "1 hafta önce"), (30, "1 ay önce"), (91, "3 ay önce"), (182, "6 ay önce"), (365, "1 yıl önce")]
ARALIK_S = {"sa": [50, 100, 200, 250, 300, 400, 500, 600, 750, 1000, 1500, 2000],
            "km": [2500, 5000, 7500, 10000, 15000, 20000, 30000, 40000, 60000, 80000]}
ARALIK_AY = [3, 6, 12, 24, 36, 60]


def kacis(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def sayi(x):
    tam = f"{int(abs(x)):,}".replace(",", ".")
    kesir = round(abs(x) - int(abs(x)), 1)
    return ("-" if x < 0 else "") + tam + (f",{int(kesir * 10)}" if kesir else "")


def gun_yaz(t, yil=True):
    t = tarih(t)
    return f"{t.day} {AY_ADI[t.month - 1]}" + (f" {t.year}" if yil else "")


def sure_yaz(gun):
    gun = abs(gun)
    if gun < 60:
        return f"{gun} gün"
    return f"{round(gun / 30.44)} ay" if gun < 730 else f"{sayi(round(gun / 365.25, 1))} yıl"


def oku(ad, varsayilan):
    try:
        with open(os.path.join(VERI, ad), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return varsayilan


def yaz(ad, veri):
    os.makedirs(VERI, exist_ok=True)
    yol = os.path.join(VERI, ad)
    with open(yol + ".tmp", "w", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False, indent=1)
    os.replace(yol + ".tmp", yol)


def ib(metin, veri):
    assert len(veri.encode()) <= 64, veri
    return {"text": metin, "callback_data": veri}


def satirla(d, n):
    return [d[k:k + n] for k in range(0, len(d), n)]


def klavye(*satirlar):
    return {"inline_keyboard": [s for s in satirlar if s]}


def aralik_yaz(s, ay, birim):
    return " / ".join([x for x in (f"{sayi(s)} {birim}" if s else "", f"{ay} ay" if ay else "") if x])


def kalan_yaz(d):
    """'35 sa kaldı, tahminen 12 Şubat' gibi kısa durum metni"""
    b, ks, kg = d["birim"], d["kalan_s"], d["kalan_gun"]
    if d["durum"] == "bilinmiyor":
        return "son bakım bilinmiyor"
    if d["durum"] == "gecikti":
        p = []
        if ks is not None and ks <= 0:
            p.append(("tahminen " if d["tahmini"] else "") + (f"{sayi(-ks)} {b} geçti" if ks else f"{b} doldu"))
        if kg is not None and kg <= 0:
            p.append(f"süresi {sure_yaz(kg)} geçti" if kg else "süresi bugün doldu")
        return ", ".join(p)
    p = []
    if ks is not None:
        p.append(f"{sayi(ks)} {b}")
    if kg is not None:
        p.append(sure_yaz(kg))
    m = " / ".join(p) + " kaldı" if p else "takip edilemiyor"
    if d["neden"] == "sayac" and d["durum"] == "yakin":
        m += f", tahminen {gun_yaz(d['bitis'], False)}"
    return m


class Bot:
    def __init__(self, token, repo=None, gh_token=None, depo=True):
        self.token, self.repo, self.gh_token, self.depo = token, repo, gh_token, depo
        self.kayit = oku("kayitlar.json", hesap.bos())
        self.durum = oku("bot.json", {})
        self.chat_id = self.sahip_coz()
        self.bekleyen = None  # yazılı cevap beklenen soru
        self.push_bekliyor = False
        self.gunluk_tekrar = 0
        self.kod = self.kod_surumu()

    # ---------- zaman ----------
    def simdi(self):
        return dt.datetime.now(TZ)

    def bugun(self):
        return self.simdi().date()

    # ---------- sahip (depo herkese açık olduğu için Telegram kimliği şifreli durur) ----------
    def _anahtar(self, ek):
        return hmac.new(self.token.encode(), ek.encode(), hashlib.sha256)

    def sahip_yaz(self, cid):
        maske = int.from_bytes(self._anahtar("sahip").digest()[:8], "big")
        self.durum["sahip"] = f"{int(cid) ^ maske:x}:{self._anahtar(f'etiket{cid}').hexdigest()[:12]}"
        self.chat_id = int(cid)

    def sahip_coz(self):
        try:
            a, etiket = self.durum["sahip"].split(":")
            cid = int(a, 16) ^ int.from_bytes(self._anahtar("sahip").digest()[:8], "big")
            return cid if hmac.compare_digest(self._anahtar(f"etiket{cid}").hexdigest()[:12], etiket) else None
        except (KeyError, ValueError):
            return None

    # ---------- depo ----------
    def git(self, *a):
        return subprocess.run(["git", *a], cwd=KOK, check=True, capture_output=True, text=True)

    def kod_surumu(self):
        if not self.depo:
            return None
        try:
            return self.git("rev-parse", "HEAD:bakim").stdout.strip()
        except Exception:
            return None

    def cek(self):
        """Depodaki yeni sürümü al (program güncellemeleri için)."""
        try:
            self.git("pull", "-q", "--rebase", "origin", "main")
        except Exception as e:
            log.warning("git pull: %s", getattr(e, "stderr", e))
            subprocess.run(["git", "rebase", "--abort"], cwd=KOK, capture_output=True)

    def it(self):
        for n in range(4):
            try:
                self.git("push", "-q", "origin", "HEAD:main")
                self.push_bekliyor = False
                return True
            except subprocess.CalledProcessError as e:
                log.warning("git push: %s", e.stderr)
                self.cek()
                time.sleep(2 * n)
        self.push_bekliyor = True
        return False

    def kaydet(self, mesaj):
        """Bütün dosyaları yaz ve depoya gönder."""
        yaz("kayitlar.json", self.kayit)
        yaz("bot.json", self.durum)
        yaz("durum.json", self.sayfa_verisi())
        if not self.depo:
            return True
        self.git("add", "docs/veri")
        if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=KOK).returncode:
            self.git("commit", "-q", "-m", mesaj)
        return self.it()

    def sayfa_verisi(self):
        out = []
        for d in hesap.tum_durum(self.kayit, self.bugun()):
            m = MAKINE[d["id"]]
            sec = m.get("secenek")
            secili = sec and next(x["ad"] for x in sec["liste"] if x["id"] == hesap.ayar(self.kayit, m["id"]).get("secenek", sec["vars"]))
            isl = [{**{k: x[k] for k in ("is", "ad", "tur", "sessiz", "durum", "guven", "s", "ay", "elle", "kalan_s", "kalan_gun", "bitis", "neden",
                                         "son_t", "son_v", "tahmini")}, "malzeme": self.malzeme(x), "metin": kalan_yaz(x),
                    "aciklama": next((i.get("not") for i in m["isler"] if i["id"] == x["is"]), None)} for x in d["isler"]]
            ad = {i["id"]: i["ad"] for i in m["isler"]}
            gec = sorted((b for b in self.kayit["bakim"] if b["m"] == m["id"]), key=lambda b: (b["t"], b["id"]), reverse=True)
            out.append({**{k: d[k] for k in ("id", "durum", "say", "sayac", "tahmin", "sayacsiz")}, "isler": isl,
                        "ad": m["ad"], "yil": m["yil"], "tur": m["tur"], "birim": m["birim"], "bilgi": m.get("bilgi"),
                        "secenek": sec and {"ad": sec["ad"], "deger": secili},
                        "gecmis": [{"t": b["t"], "v": b.get("v"), "isler": [ad.get(x, x) for x in b["isler"]]} for b in gec[:40]]})
        return {"guncel": self.simdi().isoformat(timespec="minutes"), "makineler": out}

    # ---------- gönderme ----------
    def soyle(self, metin, kl=None):
        telegram.gonder(self.token, self.chat_id, metin, kl)

    # ---------- kayıt işlemleri ----------
    def yeni_id(self):
        kullanilan = {x["id"] for l in ("sayac", "bakim") for x in self.kayit[l]}
        n = int(time.time() * 1000)
        while f"{n:x}" in kullanilan:
            n += 1
        return f"{n:x}"

    def ofs_tarihte(self, mid, t):
        l = sorted((o for o in self.kayit["sayac"] if o["m"] == mid), key=lambda o: (o["t"], o.get("ofs", 0)))
        once = [o for o in l if o["t"] <= t.isoformat()]
        return (once[-1] if once else l[0]).get("ofs", 0) if l else 0

    def sayac_sorunu(self, mid, v, t):
        """Bugünkü okuma öncekiyle uyuşuyor mu? None / 'dusuk' / 'cok'"""
        ofs = hesap.ofset(self.kayit, mid)
        once = [(x, k - ofs) for x, k in hesap.okumalar(self.kayit, mid) if x < t]
        if not once:
            return None
        t0, v0 = once[-1]
        if v < v0:
            return "dusuk"
        gun = (t - t0).days + 1
        return "cok" if v - v0 > gun * (24 if MAKINE[mid]["birim"] == "sa" else 1500) else None

    def sayac_ekle(self, mid, v, t, ofs=None):
        """Aynı günün eski okumasını değiştirir."""
        ofs = hesap.ofset(self.kayit, mid) if ofs is None else ofs
        self.kayit["sayac"] = [o for o in self.kayit["sayac"] if not (o["m"] == mid and o["t"] == t.isoformat())]
        r = {"id": self.yeni_id(), "m": mid, "t": t.isoformat(), "v": v, "ofs": ofs}
        self.kayit["sayac"].append(r)
        self.kayit["ayar"].get(mid, {}).pop("sayacsiz", None)
        return r

    def sayac_kaydet(self, mid, v, zorla=None):
        """(metin, klavye). zorla: None | 'o' (onaylandı) | 'd' (önceki okuma yanlıştı) | 'r' (sayaç değişti)"""
        m, t, b = MAKINE[mid], self.bugun(), MAKINE[mid]["birim"]
        sorun = self.sayac_sorunu(mid, v, t)
        if sorun and not zorla:
            _, v0 = [(x, k - hesap.ofset(self.kayit, mid)) for x, k in hesap.okumalar(self.kayit, mid) if x < t][-1]
            if sorun == "dusuk":
                return (f"⚠️ <b>{kacis(m['ad'])}</b>: yazdığınız {sayi(v)} {b}, önceki kayıttan ({sayi(v0)} {b}) düşük. Hangisi?",
                        klavye([ib("✏️ Önceki kayıt yanlıştı", f"sz:{mid}:{v}:d")], [ib("🔄 Sayaç değişti / sıfırlandı", f"sz:{mid}:{v}:r")],
                               [ib("↩️ Yeniden yaz", f"s:{mid}:?"), ib("✖ Vazgeç", "x")]))
            return (f"⚠️ <b>{kacis(m['ad'])}</b>: önceki kayıt {sayi(v0)} {b}, yazdığınız {sayi(v)} {b}. Fark çok büyük görünüyor. Doğru mu?",
                    klavye([ib("✅ Doğru, kaydet", f"sz:{mid}:{v}:o")], [ib("↩️ Yeniden yaz", f"s:{mid}:?"), ib("✖ Vazgeç", "x")]))
        ofs = hesap.ofset(self.kayit, mid)
        if zorla == "d":
            self.kayit["sayac"] = [o for o in self.kayit["sayac"] if not (o["m"] == mid and o["v"] + o.get("ofs", 0) > v + ofs)]
        elif zorla == "r":
            r = [k for x, k in hesap.okumalar(self.kayit, mid) if x < t]
            ofs = r[-1] - v  # makinenin toplam çalışması kaldığı yerden sürer
        self.sayac_ekle(mid, v, t, ofs)
        metin = f"✅ <b>{kacis(m['ad'])}</b>: {sayi(v)} {b} kaydedildi."
        l = [d for d in hesap.makine_durumu(self.kayit, mid, t)["isler"] if d["durum"] in ("gecikti", "yakin") and not d["sessiz"]]
        if l:
            metin += "\n\n" + "\n".join(f"{SIMGE[d['durum']]} {kacis(d['ad'])}: {kalan_yaz(d)}" for d in l[:6])
        sirada = self.guncellenmeyen()
        kl = klavye([ib(f"Sıradaki: {MAKINE[sirada[0]]['kisa']} ▶", f"s:{sirada[0]}")] if sirada else [],
                    [ib("⏱ Liste", "s")] + ([ib("🔧 Bakım yapıldı", f"b:{mid}")] if l else []))
        if not sirada:
            metin += "\n\nBütün makineler güncel. 👍"
        return metin, kl

    def guncellenmeyen(self, gun=7):
        sinir = self.bugun() - dt.timedelta(days=gun)
        return [m["id"] for m in MAKINELER if not hesap.sayacsiz(self.kayit, m["id"])
                and ((so := hesap.son_okuma(self.kayit, m["id"])) is None or so[0] <= sinir)]

    def bakim_kaydet(self, mid, isler, t, v):
        """(metin, klavye)"""
        m, b = MAKINE[mid], MAKINE[mid]["birim"]
        bugun = self.bugun()
        if v is not None:
            ofs = self.ofs_tarihte(mid, t)
            r = hesap.okumalar(self.kayit, mid)
            alt = [x for x in r if x[0] < t]
            ust = [x for x in r if x[0] > t]
            if (alt and v + ofs < alt[-1][1]) or (ust and v + ofs > ust[0][1]):
                t2, k2 = alt[-1] if alt and v + ofs < alt[-1][1] else ust[0]
                return (f"⚠️ {gun_yaz(t)} için {sayi(v)} {b} yazdınız, ama {gun_yaz(t2)} tarihindeki kayıt {sayi(k2 - ofs)} {b}. "
                        "İkisi birbiriyle uyuşmuyor; bakım kaydedilmedi.\nSayacı yeniden yazın ya da bilmiyorsanız “Bilmiyorum” deyin.",
                        self.sayac_sor(mid, self.maske(mid, isler), t)[1])
            self.sayac_ekle(mid, v, t, ofs)
        else:
            ofs = 0
            if t == bugun and not hesap.sayacsiz(self.kayit, mid):
                k, _ = hesap.simdiki(self.kayit, mid, bugun)
                if k is not None:
                    ofs = hesap.ofset(self.kayit, mid)
                    v = round(k - ofs)
        kid = self.yeni_id()
        self.kayit["bakim"].append({"id": kid, "m": mid, "isler": isler, "t": t.isoformat(), "v": v, "ofs": ofs})
        sat = []
        for x in m["isler"]:
            if x["id"] not in isler:
                continue
            d = hesap.is_durumu(self.kayit, mid, x, bugun)
            sat.append(f"{SIMGE[d['durum']]} {kacis(x['ad'])}: " + (
                kalan_yaz(d) if d["durum"] != "iyi" else "sıradaki " + aralik_yaz(d["kalan_s"], None, b) +
                (" sonra ya da " if d["kalan_s"] and d["kalan_gun"] else " sonra" if d["kalan_s"] else "") +
                (f"en geç {gun_yaz(hesap.ay_ekle(t, d['ay']))}" if d["ay"] else "")))
        metin = (f"✅ <b>{kacis(m['ad'])}</b> bakımı kaydedildi\n{gun_yaz(t)}" + (f", {sayi(v)} {b}" if v is not None else ", sayaç bilinmiyor")
                 + "\n\n" + "\n".join(sat))
        return metin, klavye([ib("↩️ Geri al", f"gb:{kid}"), ib("🔧 Başka bakım gir", "b")])

    # ---------- menüler ----------
    def saat_listesi(self, baslik=None):
        eski = set(self.guncellenmeyen())
        d = []
        for m in MAKINELER:
            so = hesap.son_okuma(self.kayit, m["id"])
            if hesap.sayacsiz(self.kayit, m["id"]):
                d.append(ib(f"🚫 {m['kisa']}", f"s:{m['id']}"))
            else:
                d.append(ib(f"{'▫️' if m['id'] in eski else '✅'} {m['kisa']}: {sayi(so[1]) if so else '?'}", f"s:{m['id']}"))
        n = len(eski)
        metin = (baslik or "⏱ <b>Saat/km gir</b>") + "\nMakineyi seçin. " + (
            f"{n} makine güncelleme bekliyor (▫️)." if n else "Hepsi son 7 gün içinde güncellendi.")
        return metin, klavye(*satirla(d, 2), [ib("✖ Kapat", "x")])

    def saat_makine(self, mid):
        m, b = MAKINE[mid], MAKINE[mid]["birim"]
        so = hesap.son_okuma(self.kayit, mid)
        if hesap.sayacsiz(self.kayit, mid):
            return (f"🚫 <b>{kacis(m['ad'])}</b>\nSayacı bozuk olarak işaretli; bakımları yalnızca tarihe göre takip ediliyor.",
                    klavye([ib("✅ Sayaç artık çalışıyor", f"mc:{mid}")], [ib("← Liste", "s")]))
        if not so:
            self.bekleyen = ("s", mid)
            return (f"⏱ <b>{kacis(m['ad'])}</b>\nGöstergedeki {'çalışma saatini' if b == 'sa' else 'kilometreyi'} yazın "
                    f"(örn. <code>{'4512' if b == 'sa' else '185000'}</code>).",
                    klavye([ib("🚫 Sayaç bozuk", f"mc:{mid}")], [ib("← Liste", "s")]))
        k, tahmini = hesap.simdiki(self.kayit, mid, self.bugun())
        metin = f"⏱ <b>{kacis(m['ad'])}</b>\nSon kayıt: {sayi(so[1])} {b} ({gun_yaz(so[0])})"
        if tahmini:
            metin += f"\nBugün için tahmin: {sayi(round(k - hesap.ofset(self.kayit, mid)))} {b}"
        metin += "\n\nO günden beri ne kadar çalıştı?"
        return metin, klavye([ib("Çalışmadı", f"s:{mid}:0")] + [ib(f"+{sayi(x)}", f"s:{mid}:{x}") for x in EK[b]],
                             [ib("✍️ Göstergedeki sayıyı yaz", f"s:{mid}:?")], [ib("🚫 Sayaç bozuk", f"mc:{mid}"), ib("← Liste", "s")])

    def bakim_listesi(self):
        d = []
        for x in hesap.tum_durum(self.kayit, self.bugun()):
            d.append(ib(f"{SIMGE[x['durum']]} {MAKINE[x['id']]['kisa']}", f"b:{x['id']}"))
        return "🔧 <b>Bakım yapıldı</b>\nHangi makine?", klavye(*satirla(d, 2), [ib("✖ Kapat", "x")])

    def maske(self, mid, isler):
        return sum(1 << n for n, x in enumerate(MAKINE[mid]["isler"]) if x["id"] in isler)

    def maskeden(self, mid, maske):
        return [x["id"] for n, x in enumerate(MAKINE[mid]["isler"]) if maske >> n & 1]

    def bakim_sec(self, mid, maske):
        m = MAKINE[mid]
        gorunen = {x["id"] for x in hesap.isler(self.kayit, mid)}
        bugun, sat, tum = self.bugun(), [], 0
        for n, x in enumerate(m["isler"]):
            if x["id"] not in gorunen:
                continue
            tum |= 1 << n
            d = hesap.is_durumu(self.kayit, mid, x, bugun)
            sat.append([ib(f"{'✅' if maske >> n & 1 else SIMGE[d['durum']]} {x['ad']}", f"b:{mid}:{maske ^ (1 << n):x}")])
        k = bin(maske).count("1")
        alt = [ib("Hiçbiri" if maske == tum else "Tümünü seç", f"b:{mid}:{0 if maske == tum else tum:x}"), ib("← Makineler", "b")]
        return (f"🔧 <b>{kacis(m['ad'])}</b>\nYapılan işlere dokunun (birden çok seçebilirsiniz), sonra devam edin.",
                klavye([ib(f"▶ Devam ({k} iş)", f"bt:{mid}:{maske:x}")] if k else [], *sat,
                       [ib(f"▶ Devam ({k} iş)", f"bt:{mid}:{maske:x}")] if k else [], alt))

    def secim_ozeti(self, mid, maske):
        s = set(self.maskeden(mid, maske))
        return ", ".join(kacis(x["ad"]) for x in MAKINE[mid]["isler"] if x["id"] in s)

    def tarih_sor(self, mid, maske):
        bugun = self.bugun()
        d = [ib(ad, f"bv:{mid}:{maske:x}:{(bugun - dt.timedelta(days=n)).strftime('%y%m%d')}") for n, ad in GUNLER]
        return (f"🔧 <b>{kacis(MAKINE[mid]['ad'])}</b>: {self.secim_ozeti(mid, maske)}\n\nNe zaman yapıldı?",
                klavye(d[:2], d[2:4], d[4:], [ib("📅 Tarih yaz", f"bd:{mid}:{maske:x}")], [ib("← Geri", f"b:{mid}:{maske:x}"), ib("✖ Vazgeç", "x")]))

    def sayac_sor(self, mid, maske, t):
        m, b, ts = MAKINE[mid], MAKINE[mid]["birim"], t.strftime("%y%m%d")
        so = hesap.son_okuma(self.kayit, mid)
        self.bekleyen = ("bk", mid, maske, t.isoformat())
        metin = f"🔧 <b>{kacis(m['ad'])}</b>, {gun_yaz(t)}\n\nBakım yapıldığında sayaç kaçtı? Sayıyı yazın"
        d = []
        if t == self.bugun() and so:
            metin += f" ya da seçin (son kayıt {sayi(so[1])} {b}, {gun_yaz(so[0], False)})"
            d = [ib(sayi(so[1] + x), f"bk:{mid}:{maske:x}:{ts}:{so[1] + x}") for x in [0] + EK[b][:2]]
        return metin + ".", klavye(d, [ib("🤷 Bilmiyorum", f"bk:{mid}:{maske:x}:{ts}:-"), ib("✖ Vazgeç", "x")])

    def durum_metni(self):
        l = hesap.tum_durum(self.kayit, self.bugun())
        l.sort(key=lambda d: hesap.SIRA[d["durum"]])
        sat = []
        for d in l:
            m, s = MAKINE[d["id"]], d["say"]
            p = [f"{s['gecikti']} iş gecikti"] if s["gecikti"] else []
            p += [f"{s['yakin']} iş yaklaşıyor"] if s["yakin"] else []
            p += [f"{s['bilinmiyor']} işin son tarihi bilinmiyor"] if s["bilinmiyor"] else []
            ust = "sayaç bozuk" if d["sayacsiz"] else f"{sayi(d['sayac']['v'])} {m['birim']}" if d["sayac"] else "sayaç girilmedi"
            sat.append(f"{SIMGE[d['durum']]} <b>{kacis(m['ad'])}</b> ({ust})\n     {', '.join(p) or 'bütün bakımları zamanında'}")
        d = [ib(MAKINE[x["id"]]["kisa"], f"m:{x['id']}") for x in l]
        return "📋 <b>Durum</b>\n\n" + "\n".join(sat) + "\n\nAyrıntı için makineye dokunun.", klavye(*satirla(d, 3))

    def makine_listesi(self):
        return ("🚜 <b>Makineler</b>\nBakım planı, geçmiş ve ayarlar için seçin.",
                klavye(*satirla([ib(m["kisa"], f"m:{m['id']}") for m in MAKINELER], 2), [ib("✖ Kapat", "x")]))

    def makine_sayfasi(self, mid):
        m, d = MAKINE[mid], hesap.makine_durumu(self.kayit, mid, self.bugun())
        b = m["birim"]
        metin = f"🚜 <b>{kacis(m['ad'])}</b>" + (f" ({m['yil']})" if m["yil"] else "") + "\n"
        if d["sayacsiz"]:
            metin += "Sayaç bozuk, yalnızca tarihe göre takip ediliyor"
        elif d["sayac"]:
            metin += f"{sayi(d['sayac']['v'])} {b} ({gun_yaz(d['sayac']['t'])})"
            if d["tahmin"]:
                metin += f", bugün tahminen {sayi(d['tahmin'])} {b}"
        else:
            metin += "Sayaç henüz girilmedi"
        sec = m.get("secenek")
        if sec:
            secili = hesap.ayar(self.kayit, mid).get("secenek", sec["vars"])
            metin += f"\n{sec['ad']}: {next(x['ad'] for x in sec['liste'] if x['id'] == secili)}"
        metin += "\n\n" + "\n".join(f"{SIMGE[x['durum']]} {kacis(x['ad'])}: {kalan_yaz(x)}" for x in d["isler"])
        if m.get("bilgi"):
            metin += f"\n\nℹ️ {kacis(m['bilgi'])}"
        return metin, klavye([ib("⏱ Saat/km gir", f"s:{mid}"), ib("🔧 Bakım yapıldı", f"b:{mid}")],
                             [ib("⚙️ Aralık ve parça kodu", f"ma:{mid}"), ib("🕘 Geçmiş", f"mg:{mid}")],
                             [ib(f"🔁 {sec['ad']} değiştir", f"mo:{mid}")] if sec else [],
                             [ib("← Makineler", "ml"), ib("✖ Kapat", "x")])

    def aralik_listesi(self, mid):
        m = MAKINE[mid]
        yok = hesap.ayar(self.kayit, mid).get("yok", [])
        sat = []
        for n, x in enumerate(m["isler"]):
            s, ay, elle = hesap.aralik(self.kayit, mid, x)
            sat.append([ib(("🚫 " if x["id"] in yok else "✍️ " if elle else "") + f"{x['ad']}: {aralik_yaz(s, ay, m['birim'])}", f"ma:{mid}:{n}")])
        return (f"⚙️ <b>{kacis(m['ad'])}</b>\nDeğiştirmek istediğiniz işi seçin. ✍️ sizin değiştirdiğiniz, 🚫 kapattığınız işler.",
                klavye(*sat, [ib("← Geri", f"m:{mid}")]))

    def aralik_is(self, mid, n):
        m, x = MAKINE[mid], MAKINE[mid]["isler"][n]
        s, ay, elle = hesap.aralik(self.kayit, mid, x)
        a = hesap.ayar(self.kayit, mid)
        kapali = x["id"] in a.get("yok", [])
        metin = (f"⚙️ <b>{kacis(m['ad'])}</b>\n<b>{kacis(x['ad'])}</b>\n\nAralık: {aralik_yaz(s, ay, m['birim'])}"
                 f"\nDayanak: {'sizin girdiğiniz değer' if elle else GUVEN[x['guven']]}")
        if x.get("not"):
            metin += f"\nℹ️ {kacis(x['not'])}"
        mal = self.malzeme({"m": mid, "is": x["id"], "malzeme": x["malzeme"]})
        if mal:
            metin += "\nParça/malzeme: " + kacis("; ".join(mal))
        if kapali:
            metin += "\n\n🚫 Bu iş bu makinede takip edilmiyor."
        return metin, klavye([ib(f"Kaç {BIRIM_ADI[m['birim']]}de bir?", f"mi:{mid}:{n}:s"), ib("Kaç ayda bir?", f"mi:{mid}:{n}:a")],
                             [ib("📝 Parça kodu yaz", f"mi:{mid}:{n}:n"), ib("✅ Takibi aç" if kapali else "🚫 Bu makinede yok", f"mi:{mid}:{n}:y")],
                             [ib("↺ Plandaki aralığa dön", f"mi:{mid}:{n}:0")] if elle else [], [ib("← Geri", f"ma:{mid}")])

    def aralik_degistir(self, mid, n, ne, v):
        x = MAKINE[mid]["isler"][n]
        s, ay, _ = hesap.aralik(self.kayit, mid, x)
        yeni = [v, ay] if ne == "s" else [s, v]
        self.kayit["ayar"].setdefault(mid, {}).setdefault("aralik", {})[x["id"]] = yeni

    def malzeme(self, d):
        ozel = hesap.ayar(self.kayit, d["m"]).get("not", {}).get(d["is"])
        return [ozel] if ozel else list(d["malzeme"])

    def gecmis(self, mid):
        m, ad = MAKINE[mid], {x["id"]: x["ad"] for x in MAKINE[mid]["isler"]}
        l = sorted((b for b in self.kayit["bakim"] if b["m"] == mid), key=lambda b: (b["t"], b["id"]), reverse=True)[:8]
        if not l:
            return f"🕘 <b>{kacis(m['ad'])}</b>\nHenüz bakım kaydı yok.", klavye([ib("🔧 Bakım yapıldı", f"b:{mid}"), ib("← Geri", f"m:{mid}")])
        sat = [f"<b>{k + 1}.</b> {gun_yaz(b['t'])}" + (f", {sayi(b['v'])} {m['birim']}" if b.get("v") is not None else "")
               + "\n     " + kacis(", ".join(ad.get(x, x) for x in b["isler"])) for k, b in enumerate(l)]
        d = [ib(f"🗑 {k + 1}", f"gs:{b['id']}") for k, b in enumerate(l)]
        return f"🕘 <b>{kacis(m['ad'])}</b>, son bakımlar\n\n" + "\n".join(sat) + "\n\nYanlış kaydı silmek için numarasına dokunun.", \
            klavye(*satirla(d, 4), [ib("← Geri", f"m:{mid}")])

    def alisveris(self, tumu=False):
        bugun = self.bugun()
        durumlar = hesap.tum_durum(self.kayit, bugun)
        sinir = bugun + dt.timedelta(days=45)
        dolan = {(d["m"], d["is"]) for d in hesap.aralikta_dolan(durumlar, bugun, sinir)}
        dolan |= {(d["m"], d["is"]) for x in durumlar for d in x["isler"] if d["durum"] == "yakin"}

        def bolum(sec):
            sat = []
            for x in durumlar:
                isl = [d for d in x["isler"] if d["tur"] == "degisim" and sec(d)]
                if isl:
                    sat.append(f"<b>{kacis(MAKINE[x['id']]['ad'])}</b>\n" + "\n".join(f"▫️ {kacis(p)}" for d in isl for p in self.malzeme(d)))
            return "\n".join(sat)

        bas = bolum(lambda d: (d["m"], d["is"]) in dolan)
        bil = bolum(lambda d: d["durum"] == "bilinmiyor" and (tumu or d["oncelik"] == 1))
        metin = "🛒 <b>Alışveriş listesi</b>\n\n" + (
            f"<b>Zamanı gelen ve 45 gün içinde dolacak işler</b>\n{bas}" if bas else "Önümüzdeki 45 günde zamanı dolan parça değişimi görünmüyor.")
        if bil:
            metin += ("\n\n<b>Son bakımı bilinmeyenler" + ("" if tumu else ", önce motor yağları") + f"</b>\n{bil}")
        kl = klavye([ib("Bilinmeyenlerin tamamını göster", "av:t")]) if bil and not tumu else None
        return metin + "\n\nParça kodlarını almadan önce şasi numarasıyla doğrulatın.", kl

    # ---------- gelen mesajlar ----------
    def isle(self, up):
        if "callback_query" in up:
            return self.dugme(up["callback_query"])
        msg = up.get("message") or {}
        metin, sohbet = (msg.get("text") or "").strip(), msg.get("chat") or {}
        if not metin or sohbet.get("type") != "private":
            return
        cid = sohbet["id"]
        if self.chat_id is None:
            if not metin.startswith("/start"):
                return
            self.sahip_yaz(cid)
            b = self.bugun()
            self.durum.update(aylik=b.strftime("%Y-%m"), hatirlat=b.strftime("%Y-%m"), gun=b.isoformat())
            self.kaydet_bildir("Bot bağlandı")  # önce kaydet: karşılama mesajında sorun çıksa da sahip kayıtlı kalsın
            return self.karsila()
        if cid != self.chat_id:
            return
        self.yazi(metin)

    def karsila(self):
        self.soyle("👋 <b>Merhaba! Makine bakım botu bağlandı.</b>\n\n"
                   f"{len(MAKINELER)} makinenin bakım planı hazır. Başlamak için iki adım var:\n\n"
                   "<b>1. Saatleri girin.</b> ⏱ Saat/km gir düğmesinden her makinenin göstergesindeki sayıyı yazın. Sayacı bozuk olanları işaretleyin.\n\n"
                   "<b>2. Bildiğiniz son bakımları girin.</b> 🔧 Bakım yapıldı düğmesinden makineyi, yapılan işleri ve tarihi seçin. "
                   "Bilmediklerinizi boş bırakın; onlar “zamanı gelmiş” sayılır ve motor yağından başlayarak listelenir.\n\n"
                   "Bundan sonra her ayın 1'inde özet gelir ve saatler yeniden sorulur. Arada yaklaşan bakım olursa ayrıca yazarım.", ANA_KLAVYE)
        self.soyle(*self.saat_listesi())

    def makine_bul(self, s):
        """'krone 1250' → ('krone', '1250')"""
        s = " " + telegram.norm(s) + " "
        for ad, mid in sorted(((a, m["id"]) for m in MAKINELER for a in m["takma"]), key=lambda x: -len(x[0])):
            if f" {ad} " in s:
                return mid, " ".join(s.replace(f" {ad} ", " ", 1).split())
        return None, s.strip()

    def yazi(self, metin):
        s, bek = telegram.norm(metin), self.bekleyen
        ana = {"⏱": self.saat_listesi, "/saat": self.saat_listesi, "🔧": self.bakim_listesi, "/bakim": self.bakim_listesi,
               "📋": self.durum_metni, "/durum": self.durum_metni, "🛒": self.alisveris, "/liste": self.alisveris,
               "🚜": self.makine_listesi, "/makineler": self.makine_listesi}
        for on, f in ana.items():
            if metin.startswith(on) or s == on.strip("/"):
                self.bekleyen = None
                return self.soyle(*f())
        if s.startswith("/start") or s.startswith("/yardim"):
            self.bekleyen = None
            return self.karsila()
        if bek:
            return self.bekleneni_isle(bek, metin)
        mid, kalan = self.makine_bul(metin)
        v = telegram.sayi_coz(kalan) if mid else None
        if v is not None:
            self.soyle(*self.sayac_kaydet(mid, v))
            return self.kaydet_bildir(f"{MAKINE[mid]['ad']}: sayaç")
        if mid and not kalan:
            return self.soyle(*self.makine_sayfasi(mid))
        v = telegram.sayi_coz(metin)
        if v is not None:
            d = [ib(m["kisa"], f"sz:{m['id']}:{v}:") for m in MAKINELER]
            return self.soyle(f"{sayi(v)} hangi makinenin sayacı?", klavye(*satirla(d, 2), [ib("✖ Vazgeç", "x")]))
        self.soyle("Bunu anlayamadım. Aşağıdaki düğmeleri kullanabilir ya da <code>jcb 4512</code> gibi yazarak saat girebilirsiniz.", ANA_KLAVYE)

    def bekleneni_isle(self, bek, metin):
        ne, mid = bek[0], bek[1]
        if ne == "s":
            v = telegram.sayi_coz(metin)
            if v is None:
                return self.soyle("Yalnızca sayıyı yazın, örneğin <code>4512</code>.")
            self.bekleyen = None
            self.soyle(*self.sayac_kaydet(mid, v))
            return self.kaydet_bildir(f"{MAKINE[mid]['ad']}: sayaç")
        if ne == "bd":
            t = telegram.tarih_coz(metin, self.bugun())
            if not t:
                return self.soyle("Tarihi anlayamadım ya da ileri bir tarih. Örnekler: <code>15.10.2026</code>, <code>ekim 2026</code>, <code>4 ay önce</code>.")
            self.bekleyen = None
            if hesap.sayacsiz(self.kayit, mid):
                self.soyle(*self.bakim_kaydet(mid, self.maskeden(mid, bek[2]), t, None))
                return self.kaydet_bildir(f"{MAKINE[mid]['ad']}: bakım")
            return self.soyle(*self.sayac_sor(mid, bek[2], t))
        if ne == "bk":
            v = telegram.sayi_coz(metin)
            if v is None:
                return self.soyle("Yalnızca sayıyı yazın ya da yukarıdaki “Bilmiyorum” düğmesine dokunun.")
            t = tarih(bek[3])
            if t == self.bugun() and self.sayac_sorunu(mid, v, t) == "cok":
                self.bekleyen = None
                return self.soyle(f"⚠️ {sayi(v)} önceki kayda göre çok yüksek görünüyor. Doğru mu?",
                                  klavye([ib("✅ Doğru, kaydet", f"bk:{mid}:{bek[2]:x}:{t.strftime('%y%m%d')}:{v}")],
                                         [ib("↩️ Yeniden yaz", f"bv:{mid}:{bek[2]:x}:{t.strftime('%y%m%d')}"), ib("✖ Vazgeç", "x")]))
            self.bekleyen = None
            self.soyle(*self.bakim_kaydet(mid, self.maskeden(mid, bek[2]), t, v))
            return self.kaydet_bildir(f"{MAKINE[mid]['ad']}: bakım")
        if ne == "ma":  # ("ma", mid, n, "s"|"a")
            v = telegram.sayi_coz(metin.replace("ay", "") if bek[3] == "a" else metin)
            if not v or v != int(v) or (bek[3] == "a" and v > 240):
                return self.soyle("Sıfırdan büyük bir tam sayı yazın.")
            self.bekleyen = None
            self.aralik_degistir(mid, bek[2], bek[3], int(v))
            self.soyle(*self.aralik_is(mid, bek[2]))
            return self.kaydet_bildir(f"{MAKINE[mid]['ad']}: aralık")
        if ne == "not":
            self.bekleyen = None
            x = MAKINE[mid]["isler"][bek[2]]
            notlar = self.kayit["ayar"].setdefault(mid, {}).setdefault("not", {})
            if telegram.norm(metin) == "sil":
                notlar.pop(x["id"], None)
            else:
                notlar[x["id"]] = metin[:200]
            self.soyle(*self.aralik_is(mid, bek[2]))
            return self.kaydet_bildir(f"{MAKINE[mid]['ad']}: parça kodu")

    def kaydet_bildir(self, mesaj):
        if not self.kaydet(mesaj):
            self.soyle("⚠️ Kayıt alındı ama GitHub'a şu an gönderilemedi. Kendiliğinden yeniden deneyeceğim; olmazsa haber veririm.")

    def dugme(self, q):
        msg = q.get("message") or {}
        cid, mid_ = (msg.get("chat") or {}).get("id"), msg.get("message_id")
        telegram.cevapla(self.token, q["id"])
        if cid is None or cid != self.chat_id:
            return
        self.bekleyen = None
        p = (q.get("data") or "").split(":")

        def goster(metin, kl=None):
            telegram.duzenle(self.token, cid, mid_, metin, kl)

        k = p[0]
        if k == "x":
            return goster("Kapatıldı.")
        basit = {"s": self.saat_listesi, "b": self.bakim_listesi, "d": self.durum_metni, "ml": self.makine_listesi, "av": self.alisveris}
        if len(p) == 1 and k in basit:
            return goster(*basit[k]())
        if k == "av":
            return goster(*self.alisveris(True))
        if k in ("gb", "gs"):
            b = next((x for x in self.kayit["bakim"] if x["id"] == p[1]), None)
            if not b:
                return goster("Bu kayıt zaten silinmiş.")
            self.kayit["bakim"].remove(b)
            if k == "gs":
                goster(*self.gecmis(b["m"]))
            else:
                goster(f"↩️ Geri alındı: <b>{kacis(MAKINE[b['m']]['ad'])}</b>, {gun_yaz(b['t'])} bakımı silindi.",
                       klavye([ib("🔧 Yeniden gir", f"b:{b['m']}")]))
            return self.kaydet_bildir("Bakım kaydı silindi")
        mid = p[1]
        if mid not in MAKINE:
            return goster("Bu makine artık listede yok.")
        ad = MAKINE[mid]["ad"]
        if k == "s":
            if len(p) == 2:
                return goster(*self.saat_makine(mid))
            if p[2] == "?":
                self.bekleyen = ("s", mid)
                return goster(f"⏱ <b>{kacis(ad)}</b>\nGöstergedeki sayıyı yazın.", klavye([ib("← Geri", f"s:{mid}")]))
            so = hesap.son_okuma(self.kayit, mid)
            if not so:
                return goster(*self.saat_makine(mid))
            goster(*self.sayac_kaydet(mid, so[1] + int(p[2]), "o"))
            return self.kaydet_bildir(f"{ad}: sayaç")
        if k == "sz":  # sz:<makine>:<değer>:<|o|d|r>
            goster(*self.sayac_kaydet(mid, telegram.sayi_coz(p[2].replace(".", ",")), p[3] or None))
            return self.kaydet_bildir(f"{ad}: sayaç")
        if k == "b":
            return goster(*self.bakim_sec(mid, int(p[2], 16) if len(p) > 2 else 0))
        if k == "bt":
            return goster(*self.tarih_sor(mid, int(p[2], 16)))
        if k == "bd":
            self.bekleyen = ("bd", mid, int(p[2], 16))
            return goster(f"🔧 <b>{kacis(ad)}</b>\nBakım tarihini yazın. Örnekler: <code>15.10.2026</code>, <code>ekim 2026</code>, <code>4 ay önce</code>.",
                          klavye([ib("← Geri", f"bt:{mid}:{p[2]}")]))
        if k in ("bv", "bk"):
            maske, t = int(p[2], 16), dt.datetime.strptime(p[3], "%y%m%d").date()
            if k == "bv" and not hesap.sayacsiz(self.kayit, mid):
                return goster(*self.sayac_sor(mid, maske, t))
            v = None if k == "bv" or p[4] == "-" else telegram.sayi_coz(p[4].replace(".", ","))
            goster(*self.bakim_kaydet(mid, self.maskeden(mid, maske), t, v))
            return self.kaydet_bildir(f"{ad}: bakım")
        if k == "m":
            return goster(*self.makine_sayfasi(mid))
        if k == "mg":
            return goster(*self.gecmis(mid))
        if k == "mc":
            a = self.kayit["ayar"].setdefault(mid, {})
            a["sayacsiz"] = not a.get("sayacsiz")
            goster(*self.saat_makine(mid))
            return self.kaydet_bildir(f"{ad}: sayaç durumu")
        if k == "mo":
            sec = MAKINE[mid]["secenek"]
            if len(p) == 2:
                secili = hesap.ayar(self.kayit, mid).get("secenek", sec["vars"])
                sat = [[ib(("✅ " if x["id"] == secili else "") + f"{x['ad']} ({aralik_yaz(*x['aralik']['motor'], MAKINE[mid]['birim'])})",
                           f"mo:{mid}:{x['id']}")] for x in sec["liste"]]
                return goster(f"🔁 <b>{kacis(ad)}</b>\n{sec['ad']}? Motor yağı aralığı buna göre değişir.", klavye(*sat, [ib("← Geri", f"m:{mid}")]))
            self.kayit["ayar"].setdefault(mid, {})["secenek"] = p[2]
            goster(*self.makine_sayfasi(mid))
            return self.kaydet_bildir(f"{ad}: {sec['ad']}")
        if k == "ma":
            return goster(*(self.aralik_listesi(mid) if len(p) == 2 else self.aralik_is(mid, int(p[2]))))
        if k == "mi":  # mi:<makine>:<iş no>:<s|a|n|y|0>[:değer]
            n, ne = int(p[2]), p[3]
            x, a = MAKINE[mid]["isler"][n], self.kayit["ayar"].setdefault(mid, {})
            if ne in ("s", "a") and len(p) == 4:
                l = ARALIK_S[MAKINE[mid]["birim"]] if ne == "s" else ARALIK_AY
                self.bekleyen = ("ma", mid, n, ne)
                birim = MAKINE[mid]["birim"] if ne == "s" else "ay"
                return goster(f"⚙️ <b>{kacis(ad)}</b>, {kacis(x['ad'])}\nYeni aralığı seçin ya da sayıyı yazın.",
                              klavye(*satirla([ib(f"{sayi(v)} {birim}", f"mi:{mid}:{n}:{ne}:{v}") for v in l], 3), [ib("← Geri", f"ma:{mid}:{n}")]))
            if ne == "n":
                self.bekleyen = ("not", mid, n)
                return goster(f"📝 <b>{kacis(ad)}</b>, {kacis(x['ad'])}\nAlışveriş listesinde görünecek parça kodunu ve miktarı yazın "
                              "(örn. <code>Mann W 940, 12 L 20W-50</code>). Eski notu kaldırmak için <code>sil</code> yazın.",
                              klavye([ib("← Geri", f"ma:{mid}:{n}")]))
            if ne == "y":
                yok = a.setdefault("yok", [])
                yok.remove(x["id"]) if x["id"] in yok else yok.append(x["id"])
            elif ne == "0":
                a.get("aralik", {}).pop(x["id"], None)
            else:
                self.aralik_degistir(mid, n, ne, int(p[4]))
            goster(*self.aralik_is(mid, n))
            return self.kaydet_bildir(f"{ad}: aralık")

    # ---------- otomatik bildirimler ----------
    @staticmethod
    def grupla(l, metin=kalan_yaz):
        """Makine başına bir blok"""
        sat, son = [], None
        for d in sorted(l, key=lambda d: (list(MAKINE).index(d["m"]), hesap.SIRA[d["durum"]], d["oncelik"])):
            if d["m"] != son:
                sat.append(f"<b>{kacis(MAKINE[d['m']]['ad'])}</b>")
                son = d["m"]
            sat.append(f"{SIMGE[d['durum']]} {kacis(d['ad'])}: {metin(d)}")
        return "\n".join(sat)

    def aylik_metin(self, durumlar):
        b = self.bugun()
        tum = [d for m in durumlar for d in m["isler"]]
        hepsi = [d for d in tum if not d["sessiz"]]
        gec = [d for d in hepsi if d["durum"] == "gecikti"]
        yak = [d for d in hepsi if d["durum"] == "yakin" or (d["durum"] == "iyi" and d["bitis"] and tarih(d["bitis"]) <= b + dt.timedelta(days=31))]
        bil = [d for d in hepsi if d["durum"] == "bilinmiyor"]
        m = f"📅 <b>{AY_ADI[b.month - 1]} {b.year} bakım özeti</b>"
        if gec:
            m += "\n\n<b>Zamanı gelen ve geçen bakımlar</b>\n" + self.grupla(gec)
        if yak:
            m += "\n\n<b>Bu ay yaklaşanlar</b>\n" + self.grupla(yak)
        if not gec and not yak:
            m += "\n\n🟢 Bu ay zamanı dolan bakım görünmüyor."
        kisa = {}  # gresleme, lastik, bıçak gibi sık kontroller: tek satırda
        for d in tum:
            if d["sessiz"] and d["durum"] == "gecikti":
                kisa.setdefault(d["ad"], []).append(MAKINE[d["m"]]["kisa"])
        if kisa:
            m += "\n\n<b>Kısa kontrollerin zamanı geldi</b>\n" + "\n".join(f"▫️ {kacis(a)}: {kacis(', '.join(l))}" for a, l in kisa.items())
        if bil:
            ilk = min(d["oncelik"] for d in bil)
            on = {}
            for d in bil:
                if d["oncelik"] == ilk:
                    on.setdefault(d["ad"], []).append(MAKINE[d["m"]]["kisa"])
            m += (f"\n\n<b>Son bakımı bilinmeyen {len(bil)} iş var.</b> Önce şunlara bakın:\n"
                  + "\n".join(f"⚪ {kacis(a)}: {kacis(', '.join(l))}" for a, l in on.items()))
        return m

    def sezon_metni(self, s, durumlar):
        b = self.bugun()
        son = hesap.ay_ekle(dt.date(b.year, s["son"], 1), 1) - dt.timedelta(days=1)
        l = [d for d in hesap.aralikta_dolan(durumlar, b, son) if not d["sessiz"]]
        kr = next(m for m in durumlar if m["id"] == SEZON_MAKINE)
        bil = [d for d in kr["isler"] if d["durum"] == "bilinmiyor" and not d["sessiz"]]
        m = (f"🌽 <b>{AY_ADI[s['bas'] - 1]} ayında {s['ad']} sezonu başlıyor</b>\n"
             f"Şu bakımların süresi {gun_yaz(son, False)} tarihine kadar dolacak. Sezonda durmamak için öncesinde yapılması iyi olur.")
        m += "\n\n" + (self.grupla(l) if l else "🟢 Sezon sonuna kadar dolacak bakım görünmüyor.")
        if bil:
            m += f"\n\n<b>{kacis(MAKINE[SEZON_MAKINE]['ad'])}, son tarihi bilinmeyenler</b>\n" + "\n".join(f"⚪ {kacis(d['ad'])}" for d in bil)
        return m + "\n\n<b>Silaj makinesinde sezon öncesi kontrol:</b> bıçaklar ve karşı bıçak, kayışlar, metal dedektörü, gresleme, yağ kaçakları."

    def sezon_sonu_metni(self, durumlar):
        kr = next(m for m in durumlar if m["id"] == SEZON_MAKINE)
        l = [d for d in kr["isler"] if d["tur"] == "degisim" and d["ay"] and d["ay"] <= 12 and (not d["son_t"] or d["son_t"] < f"{self.bugun().year}-08-15")]
        if not l:
            return None
        return (f"🍂 <b>{kacis(MAKINE[SEZON_MAKINE]['ad'])} sezonu bitti</b>\nKışa girmeden temizlik, gresleme ve şu değişimler:\n"
                + "\n".join(f"▫️ {kacis(d['ad'])}" for d in l))

    def yeni_uyarilar(self, durumlar):
        """Durumu yeni değişen ya da haftalık hatırlatması gelen işler. Uyarı notları burada güncellenir ama
        mesaj gitmeden kaydedilmez. Döner: (uyarılacak işler, yeni not sözlüğü)"""
        b, eski, yeni, l = self.bugun(), self.durum.get("uyari", {}), {}, []
        for m in durumlar:
            for d in m["isler"]:
                key = f"{d['m']}:{d['is']}"
                n = eski.get(key)
                if n and n["son"] != d["son_id"]:
                    n = None  # yeni bakım yapılmış: baştan
                if d["durum"] not in ("yakin", "gecikti") or d["sessiz"]:
                    if n:
                        yeni[key] = n
                    continue
                yeni_mi = not n or (d["durum"] == "gecikti" and n["d"] == "yakin")
                haftalik = n and n["d"] == "gecikti" == d["durum"] and b.weekday() == 0 and (b - tarih(n["t"])).days >= 6
                if yeni_mi or haftalik:
                    l.append(d)
                    n = {"d": d["durum"], "t": b.isoformat(), "son": d["son_id"]}
                yeni[key] = n
        return l, yeni

    def gunluk(self):
        """Günde bir kez, 10:00'dan sonra."""
        s, b = self.simdi(), self.bugun()
        if not self.chat_id or self.durum.get("gun") == b.isoformat() or not BILDIRIM[0] <= s.hour < BILDIRIM[1] or time.time() < self.gunluk_tekrar:
            return
        self.gunluk_tekrar = time.time() + 600  # bir şey ters giderse 10 dakika sonra yeniden dene
        durumlar = hesap.tum_durum(self.kayit, b)
        uyari, notlar = self.yeni_uyarilar(durumlar)
        ay = b.strftime("%Y-%m")
        if self.durum.get("aylik") != ay:
            self.soyle(self.aylik_metin(durumlar), klavye([ib("🔧 Bakım yapıldı", "b"), ib("🛒 Alışveriş listesi", "av")]))
            self.durum["aylik"] = ay
            self.durum["uyari"] = notlar  # özet bunları zaten söyledi
            self.soyle(*self.saat_listesi("⏱ <b>Saatleri güncelleyelim</b>"))
        elif uyari:
            hafta = all(self.durum.get("uyari", {}).get(f"{d['m']}:{d['is']}", {}).get("d") == "gecikti" for d in uyari)
            mid = {d["m"] for d in uyari}
            dgm = [ib(f"🔧 {MAKINE[x]['kisa']} yapıldı", f"b:{x}") for x in MAKINE if x in mid][:6]
            tahmini = any(d["tahmini"] or d["neden"] == "sayac" for d in uyari)
            self.soyle(("🔔 <b>Geciken bakım hatırlatması</b>" if hafta else "🔔 <b>Bakım zamanı</b>") + "\n\n" + self.grupla(uyari)
                       + ("\n\nSaat tahminle hesaplandı; göstergeye bakıp güncelleyebilirsiniz." if tahmini else ""),
                       klavye(*satirla(dgm, 2), [ib("⏱ Saat/km gir", "s"), ib("🛒 Alışveriş listesi", "av")]))
            self.durum["uyari"] = notlar
        else:
            self.durum["uyari"] = notlar
        sz = self.durum.setdefault("sezon", {})
        for x in SEZONLAR:
            if b.month == x["uyari_ay"] and sz.get(x["id"]) != b.year:
                self.soyle(self.sezon_metni(x, durumlar), klavye([ib("🛒 Alışveriş listesi", "av")]))
                sz[x["id"]] = b.year
        if b.month == SEZON_SONU_AY and sz.get("son") != b.year:
            m = self.sezon_sonu_metni(durumlar)
            if m:
                self.soyle(m, klavye([ib("🔧 Bakım yapıldı", f"b:{SEZON_MAKINE}")]))
            sz["son"] = b.year
        if b.day >= HATIRLATMA_GUNU and self.durum.get("hatirlat") != ay:
            ay_basi = b.replace(day=1)
            l = [m for m in self.guncellenmeyen((b - ay_basi).days + 1)]
            if l:
                self.soyle(*self.saat_listesi(f"⏱ <b>{len(l)} makinenin saati bu ay güncellenmedi</b>"))
            self.durum["hatirlat"] = ay
        self.durum["gun"] = b.isoformat()
        self.kaydet(f"Günlük kontrol {b.isoformat()}")

    # ---------- döngü ----------
    def yeniden_baslat(self):
        if not (self.repo and self.gh_token):
            return
        r = requests.post(f"https://api.github.com/repos/{self.repo}/actions/workflows/bot.yml/dispatches", timeout=30,
                          headers={"Authorization": f"Bearer {self.gh_token}", "Accept": "application/vnd.github+json"}, json={"ref": "main"})
        log.info("Bot yeniden başlatma: %s", r.status_code)

    def calis(self, sure=SURE):
        try:
            telegram.cagir(self.token, "setMyCommands", commands=[{"command": k, "description": a} for k, a in KOMUTLAR])
        except Exception as e:
            log.warning("Komutlar ayarlanamadı: %s", e)
        log.info("Bot dinliyor; sahibi %s", "kayıtlı" if self.chat_id else "henüz yok, /start bekleniyor")
        gun_sonu = self.simdi().replace(hour=BITIS_SAAT, minute=0, second=0, microsecond=0).timestamp()
        bitis = max(min(time.time() + sure, gun_sonu), time.time() + 60)  # 20:00'den sonra başladıysa bekleyenleri işleyip çık
        yenile, offset, son_cek = False, 0, time.time()
        while time.time() < bitis:
            try:
                ups = telegram.guncellemeler(self.token, offset, int(max(1, min(50, bitis - time.time()))))
            except Exception as e:
                log.warning("getUpdates: %s", str(e).replace(self.token, "***"))
                time.sleep(5)
                ups = []
            if ups:
                log.info("%d mesaj/düğme geldi", len(ups))
            for up in ups:
                offset = up["update_id"] + 1
                try:
                    self.isle(up)
                except Exception as e:
                    log.exception("Mesaj işlenemedi: %s", str(e).replace(self.token, "***"))
                    if self.chat_id:
                        try:
                            self.kaydet("Hata sonrası kayıt")  # cevap gönderilemese de girilen kayıt kalsın
                        except Exception:
                            log.exception("Hata sonrası kayıt yapılamadı")
                        try:
                            self.soyle("⚠️ Bir hata oldu. Son girdiğiniz kaydedildi mi diye 📋 Durum'dan bakın; görünmüyorsa yeniden girin.")
                        except Exception:
                            pass
            try:
                self.gunluk()
            except Exception as e:
                log.exception("Günlük kontrol: %s", str(e).replace(self.token, "***"))
            if self.depo and time.time() - son_cek > 300:
                son_cek = time.time()
                self.cek()
                if self.push_bekliyor:
                    self.it()
                if self.kod and self.kod_surumu() != self.kod and not self.bekleyen:
                    log.info("Program güncellendi; bot yeni sürümle yeniden başlıyor")
                    yenile = True
                    break
        if offset:
            try:
                telegram.guncellemeler(self.token, offset, 0)  # işlenenleri onayla
            except Exception:
                pass
        if self.push_bekliyor and not self.it():
            self.soyle("⚠️ Son kayıtlar GitHub'a gönderilemedi. Yarın 📋 Durum'dan kontrol edip eksik olanı yeniden girin.")
        if yenile or time.time() < gun_sonu - 300:
            self.yeniden_baslat()


def main():
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    if not token:
        log.info("TELEGRAM_TOKEN yok; bot çalışmıyor")
        return
    Bot(token, os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")).calis()


if __name__ == "__main__":
    main()
