"""Sayaç tahmini ve bakım durumu hesabı. Dosya ve Telegram'dan bağımsız; hepsi saf fonksiyon.

kayit = {"sayac": [{"id","m","t","v","ofs","kaynak"?}],      v: göstergede yazan, ofs: sayaç değişimlerinden gelen ek
         "bakim": [{"id","m","isler":[...],"t","v","ofs"}],  v None olabilir (sayaç bilinmiyor)
         "ayar":  {m: {"sayacsiz":bool, "secenek":str, "aralik":{is:[s,ay]}, "yok":[is], "not":{is:str}}}}
"""
import calendar
import datetime as dt

from .plan import ESIK, MAKINE

SIRA = {"gecikti": 0, "yakin": 1, "bilinmiyor": 2, "iyi": 3}
SIMGE = {"gecikti": "🔴", "bilinmiyor": "⚪", "yakin": "🟠", "iyi": "🟢"}


def bos():
    return {"sayac": [], "bakim": [], "ayar": {}}


def tarih(s):
    return s if isinstance(s, dt.date) else dt.date.fromisoformat(s)


def ay_ekle(t, n):
    y, a = divmod(t.year * 12 + t.month - 1 + n, 12)
    return dt.date(y, a + 1, min(t.day, calendar.monthrange(y, a + 1)[1]))


def ayar(kayit, mid):
    return kayit["ayar"].get(mid, {})


def sayacsiz(kayit, mid):
    return bool(ayar(kayit, mid).get("sayacsiz"))


def okumalar(kayit, mid):
    """Kümülatif değere (k) çevrilmiş, tarihe göre sıralı okumalar: [(tarih, k)]. Aynı günün son kaydı geçerli."""
    d = {}
    for o in kayit["sayac"]:
        if o["m"] == mid:
            d[tarih(o["t"])] = o["v"] + o.get("ofs", 0)
    return sorted(d.items())


def ofset(kayit, mid):
    l = [o for o in kayit["sayac"] if o["m"] == mid]
    return max((o.get("ofs", 0) for o in l), default=0)


def son_okuma(kayit, mid):
    """(tarih, göstergedeki değer) ya da None"""
    r = okumalar(kayit, mid)
    return (r[-1][0], r[-1][1] - ofset(kayit, mid)) if r else None


def aktif_gun(mid, a, b):
    """(a, b] aralığında makinenin çalıştığı aylara düşen gün sayısı."""
    if b <= a:
        return 0
    aylar = MAKINE[mid].get("aylar")
    if not aylar:
        return (b - a).days
    n, t = 0, a
    while t < b:
        t += dt.timedelta(days=1)
        n += t.month in aylar
    return n


def hiz(kayit, mid):
    """Çalıştığı günlerde günlük ortalama kullanım; hesaplanamıyorsa None."""
    r = okumalar(kayit, mid)
    if sayacsiz(kayit, mid) or len(r) < 2:
        return None
    son_t, son_k = r[-1]
    pencere = 420 if MAKINE[mid].get("aylar") else 150
    adaylar = [x for x in r[:-1] if (son_t - x[0]).days <= pencere] or [r[-2]]
    for t, k in (adaylar[0], r[0]):
        g = aktif_gun(mid, t, son_t)
        if g >= 14:
            return max(0.0, (son_k - k) / g)
    return None


def simdiki(kayit, mid, bugun):
    """(kümülatif tahmin, tahmini_mi) ya da (None, False)"""
    r = okumalar(kayit, mid)
    if sayacsiz(kayit, mid) or not r:
        return None, False
    t, k = r[-1]
    h = hiz(kayit, mid)
    ek = (h or 0) * aktif_gun(mid, t, bugun)
    return k + ek, ek >= 1


def k_tarihte(kayit, mid, t):
    """Geçmiş bir tarihteki sayaç: iki okumanın arasındaysa orantıyla, ilk okumadan önceyse kullanım hızıyla geriye doğru."""
    r = okumalar(kayit, mid)
    for (t1, k1), (t2, k2) in zip(r, r[1:]):
        if t1 <= t <= t2:
            g = aktif_gun(mid, t1, t2)
            return k1 + (k2 - k1) * (aktif_gun(mid, t1, t) / g if g else 0)
    if r and t == r[0][0]:
        return r[0][1]
    if r and t < r[0][0] and (h := hiz(kayit, mid)) is not None:
        return max(0, r[0][1] - h * aktif_gun(mid, t, r[0][0]))
    return None


def aralik(kayit, mid, is_):
    """(sayaç aralığı, ay aralığı, elle_mi). Öncelik: elle girilen > seçenek (yağ tipi, koşul) > plan."""
    a = ayar(kayit, mid)
    if is_["id"] in a.get("aralik", {}):
        s, ay = a["aralik"][is_["id"]]
        return s, ay, True
    sec = MAKINE[mid].get("secenek")
    if sec:
        secili = a.get("secenek", sec["vars"])
        for x in sec["liste"]:
            if x["id"] == secili and is_["id"] in x["aralik"]:
                s, ay = x["aralik"][is_["id"]]
                return s, ay, False
    return is_["s"], is_["ay"], False


def isler(kayit, mid):
    yok = ayar(kayit, mid).get("yok", [])
    return [x for x in MAKINE[mid]["isler"] if x["id"] not in yok]


def son_bakim(kayit, mid, is_id):
    l = [b for b in kayit["bakim"] if b["m"] == mid and is_id in b["isler"]]
    return max(l, key=lambda b: (b["t"], b["id"])) if l else None


def dolacagi_gun(kayit, mid, kalan, bugun):
    """Kalan sayaç bu kullanım hızıyla hangi gün biter?"""
    h = hiz(kayit, mid)
    if kalan <= 0:
        return bugun
    if not h:
        return None
    t = bugun
    for _ in range(1100):
        t += dt.timedelta(days=1)
        kalan -= h * aktif_gun(mid, t - dt.timedelta(days=1), t)
        if kalan <= 0:
            return t
    return None


def is_durumu(kayit, mid, is_, bugun):
    s, ay, elle = aralik(kayit, mid, is_)
    birim = MAKINE[mid]["birim"]
    d = {"m": mid, "is": is_["id"], "ad": is_["ad"], "tur": is_["tur"], "guven": is_["guven"], "sessiz": is_["sessiz"],
         "oncelik": is_["oncelik"], "malzeme": is_["malzeme"], "s": s, "ay": ay, "elle": elle, "birim": birim,
         "kalan_s": None, "kalan_gun": None, "bitis": None, "neden": None, "son_t": None, "son_v": None, "son_id": None, "tahmini": False}
    b = son_bakim(kayit, mid, is_["id"])
    if not b:
        d["durum"] = "bilinmiyor"
        return d
    bt = tarih(b["t"])
    d.update(son_t=b["t"], son_v=b.get("v"), son_id=b["id"])
    adaylar = []
    k_simdi, tahmini = simdiki(kayit, mid, bugun)
    kb = b["v"] + b.get("ofs", 0) if b.get("v") is not None else k_tarihte(kayit, mid, bt)
    if s and k_simdi is not None and kb is not None:
        d["kalan_s"] = round(kb + s - k_simdi)
        # yalnızca tahminle dolmuş görünüyorsa belirt
        d["tahmini"] = d["kalan_s"] <= 0 and (b.get("v") is None or (tahmini and kb + s > okumalar(kayit, mid)[-1][1]))
        g = dolacagi_gun(kayit, mid, d["kalan_s"], bugun)
        if g:
            adaylar.append((g, "sayac"))
    if ay:
        son = ay_ekle(bt, ay)
        d["kalan_gun"] = (son - bugun).days
        adaylar.append((son, "takvim"))
    if adaylar:
        g, neden = min(adaylar)
        d["bitis"], d["neden"] = g.isoformat(), neden
    esik_s = min(ESIK[birim], (s or 0) * 0.25)
    esik_g = min(ESIK["gun"], (ay or 0) * 30 * 0.25)
    ks, kg = d["kalan_s"], d["kalan_gun"]
    if (ks is not None and ks <= 0) or (kg is not None and kg <= 0):
        d["durum"] = "gecikti"
    elif (ks is not None and ks <= esik_s) or (kg is not None and kg <= esik_g) or \
            (d["bitis"] and d["neden"] == "sayac" and (tarih(d["bitis"]) - bugun).days <= ESIK["gun"]
             and ks is not None and ks <= s * 0.5):
        d["durum"] = "yakin"
    else:
        d["durum"] = "iyi"
    return d


def makine_durumu(kayit, mid, bugun):
    l = [is_durumu(kayit, mid, x, bugun) for x in isler(kayit, mid)]
    l.sort(key=lambda d: (d["sessiz"], SIRA[d["durum"]], d["oncelik"], d["bitis"] or "9999"))
    k, tahmini = simdiki(kayit, mid, bugun)
    so = son_okuma(kayit, mid)
    # gresleme gibi sık yapılan kısa kontroller genel durumu ve sayıları etkilemez, yoksa makine hep kırmızı görünür
    say = {s: sum(d["durum"] == s and not d["sessiz"] for d in l) for s in SIRA}
    genel = next((s for s in ("gecikti", "yakin") if say[s]), None) or ("bilinmiyor" if say["bilinmiyor"] else "iyi")
    return {"id": mid, "durum": genel, "say": say, "isler": l, "sayacsiz": sayacsiz(kayit, mid),
            "sayac": so and {"t": so[0].isoformat(), "v": so[1]},
            "tahmin": round(k - ofset(kayit, mid)) if k is not None and tahmini else None, "hiz": hiz(kayit, mid)}


def tum_durum(kayit, bugun):
    return [makine_durumu(kayit, mid, bugun) for mid in MAKINE]


def aralikta_dolan(durumlar, bugun, son):
    """`son` tarihine kadar zamanı gelecek (ya da gecikmiş) işler."""
    return [d for m in durumlar for d in m["isler"]
            if d["durum"] == "gecikti" or (d["durum"] in ("yakin", "iyi") and d["bitis"] and tarih(d["bitis"]) <= son)]
