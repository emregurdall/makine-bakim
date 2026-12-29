"""Makineler ve bakım planı.

Aralık alanları: s = sayaç aralığı (makinenin birimiyle: saat ya da km), ay = takvim aralığı. Hangisi önce dolarsa o geçerli.
guven: "uretici" = üretici belgesi / teknik rapor, "benzer" = benzer modelin kılavuzu ya da genel rehber, "gecici" = temkinli tahmin.
İş sıraları bottaki düğmelerde kullanılır: yeni işleri listenin SONUNA ekle, araya sokma.
"""


def i(id, ad, s, ay, guven="gecici", tur="degisim", malzeme=(), sessiz=False, oncelik=5, not_=None):
    d = {"id": id, "ad": ad, "s": s, "ay": ay, "guven": guven, "tur": tur, "malzeme": list(malzeme),
         "sessiz": sessiz, "oncelik": oncelik}
    if not_:
        d["not"] = not_
    return d


def kontroller(gres=True, fren=True):
    l = [i("kayis", "Kayış ve hortum kontrolü", None, 12, tur="kontrol", oncelik=7),
         i("aku", "Akü ve şarj kontrolü", None, 12, tur="kontrol", oncelik=8),
         i("lastik", "Lastik ve bijon kontrolü", None, 6, tur="kontrol", oncelik=8, sessiz=True)]
    if fren:
        l.append(i("fren", "Fren kontrolü", None, 12, tur="kontrol", oncelik=6))
    if gres:
        l.append(i("gres", "Gresleme", 50, 6, tur="kontrol", oncelik=9, sessiz=True))
    return l


def fiat(on_aks=True, motor_guven="benzer", hava_guven="benzer", litre=None):
    yag = [f"Motor yağı {litre} L", "Yağ filtresi (Fiat 4648371, muadil 4625547)"] if litre else ["Motor yağı", "Yağ filtresi"]
    l = [i("motor", "Motor yağı ve filtresi", 200, 12, motor_guven, malzeme=yag, oncelik=1),
         i("hava", "Hava filtresi yağı ve temizliği", 100, 6, hava_guven, malzeme=["Hava filtresi için motor yağı 0,7 L" if litre else "Hava filtresi için motor yağı"], oncelik=4),
         i("yakit", "Yakıt filtresi", 400, 12, malzeme=["Yakıt filtresi"], oncelik=2),
         i("hidfil", "Hidrolik filtresi", 400, 12, malzeme=["Hidrolik filtresi"], oncelik=3),
         i("sanz", "Şanzıman ve hidrolik yağı", 1000, 24, malzeme=["Şanzıman / hidrolik yağı"], oncelik=3)]
    if on_aks:
        l.append(i("aks", "Ön aks yağı (dört çeker ise)", 1000, 24, malzeme=["Ön aks yağı"], oncelik=5))
    l.append(i("antifriz", "Antifriz", None, 24, malzeme=["Antifriz"], oncelik=5))
    return l + kontroller()


MAKINELER = [
    {"id": "krone", "ad": "Krone BiG X 630", "kisa": "Krone", "yil": 2020, "tur": "Silaj makinesi", "birim": "sa",
     "takma": ["krone", "silaj", "bigx", "big x"], "aylar": [3, 4, 7, 8],
     "bilgi": "Dişli kutularında yalnızca kılavuzdaki yağ (PAO Mobil SHC 630) kullanılır.",
     "isler": [
         i("motor", "Motor yağı ve filtresi", 500, 12, malzeme=["Motor yağı", "Yağ filtresi"], oncelik=1,
           not_="Aralığı motor üreticisinin kılavuzu belirler; servise doğrulatın."),
         i("yakit", "Yakıt filtreleri", 500, 12, malzeme=["Yakıt filtreleri"], oncelik=2),
         i("hid", "Hidrolik yağı ve filtreleri", 500, 24, "uretici", malzeme=["Hidrolik yağı", "Dönüş-emiş filtresi", "Yüksek basınç filtresi"], oncelik=2),
         i("disli500", "Dişli kutusu yağları (500 saatlik grup)", 500, 24, "uretici", malzeme=["Dişli yağı Mobil SHC 630"], oncelik=3,
           not_="Hangi kutuların bu grupta olduğu kılavuzun bakım tablosunda yazar."),
         i("disli1000", "Dağıtım, ara ve alt merdane dişli yağları + dişli soğutma filtresi", 1000, 12, "uretici",
           malzeme=["Dişli yağı Mobil SHC 630", "Dişli yağı soğutma filtresi"], oncelik=3, not_="1000 saat dolmasa da en geç sezon sonunda."),
         i("hava", "Hava filtresi", 500, 12, malzeme=["Hava filtresi"], oncelik=4),
         i("bicak", "Bıçak ve karşı bıçak kontrolü", 100, 6, tur="kontrol", oncelik=4, sessiz=True),
         i("antifriz", "Antifriz", 2000, 24, malzeme=["Antifriz"], oncelik=5)] + kontroller()},

    {"id": "jcb", "ad": "JCB 535-T95 Agri", "kisa": "JCB", "yil": 2016, "tur": "Telehandler", "birim": "sa",
     "takma": ["jcb", "telehandler", "forklift", "loadall"],
     "secenek": {"ad": "Çalışma koşulu", "liste": [
         {"id": "normal", "ad": "Normal", "aralik": {"motor": [500, 6], "bom": [500, 6]}},
         {"id": "agir", "ad": "Ağır / tozlu", "aralik": {"motor": [250, 3], "bom": [250, 3]}}], "vars": "normal"},
     "isler": [
         i("motor", "Motor yağı ve filtresi", 500, 6, "uretici", malzeme=["Motor yağı 15W-40, 12,5–15 L", "Yağ filtresi"], oncelik=1),
         i("yakit", "Yakıt filtreleri", 500, 6, "uretici", malzeme=["Yakıt filtresi", "Su ayırıcı filtresi"], oncelik=2),
         i("hidfil", "Hidrolik filtresi", 500, 6, "benzer", malzeme=["Hidrolik filtresi"], oncelik=3),
         i("bom", "Bom takozu ve pim kontrolü", 500, 6, "benzer", tur="kontrol", oncelik=4),
         i("hava", "Hava filtreleri (dış ve iç)", 1000, 12, "uretici", malzeme=["Dış hava filtresi", "İç hava filtresi"], oncelik=4),
         i("sanz", "Şanzıman yağı ve filtresi", 1000, 12, malzeme=["Şanzıman yağı (JCB EP 10W) 17–23 L", "Şanzıman filtresi"], oncelik=3),
         i("aks", "Aks ve poyra yağları", 1000, 12, "benzer", malzeme=["Aks yağı (JCB Gear Oil HP Plus)"], oncelik=3),
         i("hid", "Hidrolik yağı", 2000, 24, "benzer", malzeme=["Hidrolik yağı (JCB HP), depo 112–180 L"], oncelik=4),
         i("antifriz", "Antifriz", 2000, 24, "uretici", malzeme=["Antifriz (soğutma sistemi 22 L)"], oncelik=5),
         i("frenhid", "Fren hidroliği", 2000, 24, malzeme=["JCB HP15 hidrolik sıvısı 5 L (normal fren hidroliği KONMAZ)"], oncelik=4)] + kontroller()},

    {"id": "jd6215", "ad": "John Deere 6215R", "kisa": "JD 6215R", "yil": 2016, "tur": "Traktör", "birim": "sa",
     "takma": ["6215r", "6215", "215"],
     "secenek": {"ad": "Motor yağı", "liste": [
         {"id": "diger", "ad": "Başka yağ / bilmiyorum", "aralik": {"motor": [500, 12]}},
         {"id": "plus50", "ad": "Plus-50 II + orijinal filtre", "aralik": {"motor": [750, 12]}}], "vars": "diger"},
     "isler": [
         i("motor", "Motor yağı ve filtresi", 500, 12, "uretici", malzeme=["Motor yağı 23,5 L", "Yağ filtresi RE539279"], oncelik=1),
         i("yakit", "Yakıt filtreleri", 750, 24, "uretici", malzeme=["Yakıt filtreleri DZ115391 + DZ115392 (şasi no 027001 öncesi: RE556406)"], oncelik=2),
         i("hidfil", "Hidrolik ve şanzıman filtreleri", 750, 24, "uretici",
           malzeme=["Hidrolik filtresi AL203341 ya da AL169573 (pompaya göre)", "Şanzıman filtresi AL221066 (AutoPowr/IVT: AL206482)"], oncelik=3),
         i("sanz", "Şanzıman ve hidrolik yağı", 1500, 24, "uretici", malzeme=["Hy-Gard yağ 71–81 L (şanzıman tipine göre)"], oncelik=3),
         i("aks", "Ön aks ve poyra yağları", 1500, 24, "uretici", malzeme=["Hy-Gard yağ yaklaşık 14–16 L"], oncelik=4),
         i("hava", "Dış hava filtresi", 1500, 24, "uretici", malzeme=["Hava filtresi AL215053"], oncelik=4),
         i("havaic", "İç hava filtresi", 4500, 60, "uretici", malzeme=["İç hava filtresi AL215054"], oncelik=5),
         i("kabin", "Kabin hava filtreleri", 1500, 24, "uretici", malzeme=["Kabin filtresi AL220527", "Devridaim filtresi L214634 (2 adet)"], oncelik=7),
         i("karter", "Karter havalandırma filtresi", 1500, 24, "uretici", malzeme=["Karter filtresi DZ105100"], oncelik=5),
         i("antifriz", "Antifriz", 2000, 24, "benzer", malzeme=["Cool-Gard II antifriz 28 L"], oncelik=5,
           not_="Cool-Gard II kullanılıyor ve her yıl test ediliyorsa süre uzayabilir.")] + kontroller()},

    {"id": "jd6115", "ad": "John Deere 6115MC", "kisa": "JD 6115MC", "yil": 2017, "tur": "Traktör", "birim": "sa",
     "takma": ["6115mc", "6115", "115"],
     "bilgi": "Filtre kodları 6115M listesinden. Sipariş vermeden önce şasi numarasıyla doğrulatın.",
     "secenek": {"ad": "Motor yağı", "liste": [
         {"id": "diger", "ad": "Başka yağ / bilmiyorum", "aralik": {"motor": [250, 12]}},
         {"id": "plus50", "ad": "Plus-50 II + orijinal filtre", "aralik": {"motor": [500, 12]}}], "vars": "diger"},
     "isler": [
         i("motor", "Motor yağı ve filtresi", 250, 12, "benzer", malzeme=["Motor yağı 16 L", "Yağ filtresi RE504836 (kodu doğrulatın)"], oncelik=1),
         i("yakit", "Yakıt filtresi ve su ayırıcı", 500, 24, "benzer", malzeme=["Yakıt filtresi RE544394 (kodu doğrulatın)", "Su ayırıcı RE546336 (kodu doğrulatın)"], oncelik=2),
         i("hidfil", "Hidrolik ve şanzıman filtreleri", 750, 24, "benzer", malzeme=["Hidrolik filtresi AL169573 (kodu doğrulatın)", "Şanzıman filtresi AL221066 (kodu doğrulatın)"], oncelik=3),
         i("sanz", "Şanzıman ve hidrolik yağı", 1500, 24, "benzer", malzeme=["Hy-Gard yağ yaklaşık 52 L"], oncelik=3),
         i("aks", "Ön aks ve poyra yağları", 1500, 24, "benzer", malzeme=["Hy-Gard yağ yaklaşık 12–13 L"], oncelik=4),
         i("hava", "Dış hava filtresi", 1500, 24, "benzer", malzeme=["Hava filtresi AL215055 (kodu doğrulatın)"], oncelik=4),
         i("havaic", "İç hava filtresi", 4500, 60, "benzer", malzeme=["İç hava filtresi AL215054 (kodu doğrulatın)"], oncelik=5),
         i("kabin", "Kabin hava filtreleri", 1500, 24, "benzer", malzeme=["Kabin filtreleri"], oncelik=7),
         i("karter", "Karter havalandırma filtresi", 1500, 24, "benzer", malzeme=["Karter havalandırma filtresi"], oncelik=5),
         i("antifriz", "Antifriz", 2000, 24, "benzer", malzeme=["Cool-Gard II antifriz 28 L"], oncelik=5)] + kontroller()},

    {"id": "tm175", "ad": "New Holland TM 175", "kisa": "NH TM 175", "yil": None, "tur": "Traktör", "birim": "sa",
     "takma": ["tm175", "tm 175", "tm", "175", "new holland"],
     "isler": [
         i("motor", "Motor yağı ve filtresi", 300, 12, malzeme=["Motor yağı", "Yağ filtresi"], oncelik=1),
         i("yakit", "Yakıt filtreleri", 600, 12, "benzer", malzeme=["Yakıt ön filtresi", "Yakıt filtresi"], oncelik=2),
         i("hidfil", "Hidrolik ve şanzıman filtreleri", 600, 12, "benzer", malzeme=["Hidrolik filtresi", "Şanzıman filtresi"], oncelik=3),
         i("sanz", "Şanzıman, arka aks ve hidrolik yağı", 1200, 12, "benzer", malzeme=["Şanzıman / hidrolik yağı"], oncelik=3),
         i("aks", "Ön diferansiyel ve poyra yağları", 1200, 12, "benzer", malzeme=["Ön aks yağı"], oncelik=4),
         i("hava", "Dış hava filtresi", 600, 12, "benzer", malzeme=["Dış hava filtresi"], oncelik=4),
         i("havaic", "İç hava filtresi", 1200, 24, "benzer", malzeme=["İç hava filtresi"], oncelik=5),
         i("antifriz", "Antifriz", 1200, 24, "benzer", malzeme=["Antifriz"], oncelik=5)] + kontroller()},

    {"id": "kubota", "ad": "Kubota 75 BG", "kisa": "Kubota", "yil": None, "tur": "Traktör", "birim": "sa", "takma": ["kubota"],
     "isler": [
         i("motor", "Motor yağı ve filtresi", 300, 12, "benzer", malzeme=["Motor yağı", "Yağ filtresi"], oncelik=1),
         i("yakit", "Yakıt filtresi", 400, 12, malzeme=["Yakıt filtresi"], oncelik=2),
         i("hidfil", "Hidrolik filtresi", 300, 12, "benzer", malzeme=["Hidrolik filtresi"], oncelik=3),
         i("sanz", "Şanzıman ve hidrolik yağı", 600, 24, "benzer", malzeme=["Şanzıman / hidrolik yağı"], oncelik=3),
         i("aks", "Ön aks yağı (dört çeker ise)", 600, 24, malzeme=["Ön aks yağı"], oncelik=4),
         i("hava", "Hava filtresi", 600, 12, malzeme=["Hava filtresi"], oncelik=4),
         i("antifriz", "Antifriz", None, 24, malzeme=["Antifriz"], oncelik=5)] + kontroller()},

    {"id": "f8066", "ad": "Fiat 80-66", "kisa": "Fiat 80-66", "yil": 1998, "tur": "Traktör", "birim": "sa",
     "takma": ["80-66", "8066", "80 66"], "isler": fiat(motor_guven="uretici", hava_guven="uretici", litre="11,7")},
    {"id": "f7056a", "ad": "Fiat 70-56 (809)", "kisa": "70-56 (809)", "yil": 1995, "tur": "Traktör", "birim": "sa",
     "takma": ["809"], "isler": fiat()},
    {"id": "f7056b", "ad": "Fiat 70-56 (524)", "kisa": "70-56 (524)", "yil": 1995, "tur": "Traktör", "birim": "sa",
     "takma": ["524"], "isler": fiat()},
    {"id": "f7056c", "ad": "Fiat 70-56 (198)", "kisa": "70-56 (198)", "yil": 1995, "tur": "Traktör", "birim": "sa",
     "takma": ["198"], "isler": fiat()},
    {"id": "f54c", "ad": "Fiat 54 C", "kisa": "Fiat 54 C", "yil": 1998, "tur": "Traktör", "birim": "sa",
     "takma": ["54c", "54 c", "54"], "isler": fiat()},
    {"id": "steyr", "ad": "Steyr 8043", "kisa": "Steyr", "yil": 1995, "tur": "Traktör", "birim": "sa",
     "takma": ["steyr", "8043"], "isler": [
         i("motor", "Motor yağı ve filtresi", 200, 12, malzeme=["Motor yağı", "Yağ filtresi"], oncelik=1),
         i("hava", "Hava filtresi yağı ve temizliği", 200, 12, malzeme=["Hava filtresi için motor yağı"], oncelik=4),
         i("yakit", "Yakıt filtresi", 400, 12, malzeme=["Yakıt filtresi"], oncelik=2),
         i("hidfil", "Hidrolik filtresi", 400, 12, malzeme=["Hidrolik filtresi"], oncelik=3),
         i("sanz", "Şanzıman ve hidrolik yağı", 1000, 24, malzeme=["Şanzıman / hidrolik yağı"], oncelik=3),
         i("antifriz", "Antifriz", None, 24, malzeme=["Antifriz"], oncelik=5)] + kontroller()},

    {"id": "transit", "ad": "Ford Transit", "kisa": "Transit", "yil": 2012, "tur": "Kamyonet", "birim": "km", "takma": ["transit", "kamyonet"],
     "isler": [
         i("motor", "Motor yağı ve filtresi", 10000, 12, "benzer", malzeme=["Motor yağı (Ford onaylı)", "Yağ filtresi"], oncelik=1),
         i("yakit", "Yakıt filtresi", 15000, 24, "benzer", malzeme=["Yakıt filtresi"], oncelik=2),
         i("hava", "Hava filtresi", 20000, 24, malzeme=["Hava filtresi"], oncelik=4),
         i("polen", "Polen filtresi", 20000, 12, malzeme=["Polen filtresi"], oncelik=7),
         i("sanz", "Şanzıman (ve varsa diferansiyel) yağı", 80000, 60, "benzer", malzeme=["Şanzıman yağı"], oncelik=4),
         i("antifriz", "Antifriz", None, 24, "benzer", malzeme=["Antifriz"], oncelik=5),
         i("frenhid", "Fren hidroliği", None, 24, malzeme=["Fren hidroliği"], oncelik=4),
         i("triger", "Triger zinciri ses kontrolü", 20000, 12, "benzer", tur="kontrol", oncelik=4)] + kontroller(gres=False)},
    {"id": "kamyon", "ad": "Ford kamyon", "kisa": "Ford kamyon", "yil": 1981, "tur": "Kamyon", "birim": "km", "takma": ["kamyon"],
     "isler": [
         i("motor", "Motor yağı ve filtresi", 5000, 6, malzeme=["Motor yağı", "Yağ filtresi"], oncelik=1),
         i("yakit", "Yakıt filtresi", 10000, 12, malzeme=["Yakıt filtresi"], oncelik=2),
         i("hava", "Hava filtresi", 10000, 12, malzeme=["Hava filtresi"], oncelik=4),
         i("sanz", "Şanzıman ve diferansiyel yağı", 60000, 36, malzeme=["Şanzıman yağı", "Diferansiyel yağı"], oncelik=4),
         i("antifriz", "Antifriz", None, 24, malzeme=["Antifriz"], oncelik=5),
         i("frenhid", "Fren hidroliği", None, 24, malzeme=["Fren hidroliği"], oncelik=3),
         i("balata", "Balata ve fren ayarı kontrolü", 5000, 6, tur="kontrol", oncelik=2)] + kontroller(gres=False, fren=False)
     + [i("gres", "Gresleme", 2500, 6, tur="kontrol", oncelik=9, sessiz=True)]},
]
MAKINE = {m["id"]: m for m in MAKINELER}
GUVEN = {"uretici": "üretici / teknik rapor", "benzer": "benzer model ya da rehber", "gecici": "geçici tahmin"}

# Silaj sezonları: uyarı ayının 1'inde (sezondan bir ay önce) sezon sonuna kadar dolacak işler listelenir.
SEZONLAR = [{"id": "ot", "ad": "ot silajı", "uyari_ay": 2, "bas": 3, "son": 4},
            {"id": "misir", "ad": "mısır silajı", "uyari_ay": 6, "bas": 7, "son": 8}]
SEZON_MAKINE = "krone"
SEZON_SONU_AY = 9

ESIK = {"sa": 50, "km": 1000, "gun": 30}  # yaklaşan uyarısı
