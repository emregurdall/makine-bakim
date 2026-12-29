"""Telegram çağrıları ve yazılı girişleri çözme."""
import datetime as dt
import logging
import re
import time

import requests

log = logging.getLogger("telegram")
BEKLE = 2
API = "https://api.telegram.org/bot{}/{}"
TR = str.maketrans("çğıöşüâîûÇĞİÖŞÜI", "cgiosuaiucgiosui")
AYLAR = ["ocak", "subat", "mart", "nisan", "mayis", "haziran", "temmuz", "agustos", "eylul", "ekim", "kasim", "aralik"]


def cagir(token, yontem, _sure=30, **params):
    for n in range(4):
        try:
            r = requests.post(API.format(token, yontem), json=params, timeout=_sure)
            break
        except (requests.ConnectionError, requests.Timeout) as e:  # kısa kopmalar: bekleyip yeniden dene
            if n == 3:
                raise RuntimeError(f"Telegram {yontem}: bağlantı kurulamadı ({type(e).__name__})") from None
            log.warning("Telegram %s: %s, yeniden deneniyor", yontem, type(e).__name__)
            time.sleep(BEKLE * (n + 1))
    d = r.json()
    if not d.get("ok"):
        raise RuntimeError(f"Telegram {yontem}: {d.get('description')}")
    return d["result"]


def parcala(metin, sinir=3900):
    """Uzun mesajı satır sonlarından böler (HTML etiketi ortadan kesilirse Telegram reddeder)."""
    parcalar, simdi = [], ""
    for satir in metin.split("\n"):
        if len(satir) > sinir:
            satir = re.sub(r"<[^>]+>", "", satir)[:sinir]
        if simdi and len(simdi) + 1 + len(satir) > sinir:
            parcalar.append(simdi)
            simdi = satir
        else:
            simdi = f"{simdi}\n{satir}" if simdi else satir
    return [x for x in parcalar + [simdi] if x.strip()]


def gonder(token, chat_id, metin, klavye=None):
    parcalar = parcala(metin)
    for k, parca in enumerate(parcalar):
        ek = {"reply_markup": klavye} if klavye and k == len(parcalar) - 1 else {}
        cagir(token, "sendMessage", chat_id=chat_id, text=parca, parse_mode="HTML", disable_web_page_preview=True, **ek)


def duzenle(token, chat_id, mesaj_id, metin, klavye=None):
    parcalar = parcala(metin)
    if len(parcalar) > 1:  # tek mesaja sığmıyor: yeni mesaj olarak gönder
        return gonder(token, chat_id, metin, klavye)
    try:
        cagir(token, "editMessageText", chat_id=chat_id, message_id=mesaj_id, text=metin, parse_mode="HTML",
              disable_web_page_preview=True, reply_markup=klavye or {"inline_keyboard": []})
    except RuntimeError as e:
        if "not modified" in str(e):
            return
        if "can't be edited" in str(e) or "not found" in str(e):  # eski mesaj
            return gonder(token, chat_id, metin, klavye)
        raise


def cevapla(token, sorgu_id, metin=None):
    try:
        cagir(token, "answerCallbackQuery", callback_query_id=sorgu_id, **({"text": metin} if metin else {}))
    except Exception as e:  # süresi geçmiş sorgu: önemsiz
        log.info("answerCallbackQuery: %s", e)


def guncellemeler(token, offset, bekle=0):
    return cagir(token, "getUpdates", _sure=bekle + 30, offset=offset, timeout=bekle, allowed_updates=["message", "callback_query"])


def norm(s):
    return re.sub(r"\s+", " ", (s or "").translate(TR).lower()).strip()


def sayi_coz(s):
    """'4.512', '4512', '4.512,5', '12 500 km', '4512 saat' → sayı; anlaşılmazsa None"""
    s = re.sub(r"\s*(saat|sa|km|kilometre|litre)\.?$", "", norm(s)).strip()
    if re.fullmatch(r"\d{1,3}([. ]\d{3})+(,\d+)?", s):
        s = re.sub(r"[. ]", "", s)
    s = s.replace(",", ".")
    if not re.fullmatch(r"\d{1,7}(\.\d+)?", s):
        return None
    x = float(s)
    return int(x) if x == int(x) else round(x, 1)


def tarih_coz(s, bugun):
    """'dün', '15.10', '15.10.2026', 'ekim 2026', '10.2026', '3 ay önce' → tarih; gelecekse ya da anlaşılmazsa None"""
    s = norm(s)
    t = None
    if s == "bugun":
        t = bugun
    elif s == "dun":
        t = bugun - dt.timedelta(days=1)
    elif m := re.fullmatch(r"(\d{1,3}) (gun|hafta|ay|yil) once", s):
        t = bugun - dt.timedelta(days=round(int(m[1]) * {"gun": 1, "hafta": 7, "ay": 30.44, "yil": 365.25}[m[2]]))
    try:
        if m := re.fullmatch(r"(\d{1,2})[./ -](\d{1,2})(?:[./ -](\d{4}|\d{2}))?", s):
            y = int(m[3]) if m[3] else bugun.year
            t = dt.date(y + 2000 if y < 100 else y, int(m[2]), int(m[1]))
            if not m[3] and t > bugun:
                t = t.replace(year=y - 1)
        elif m := re.fullmatch(r"(\d{1,2})[./ -](\d{4})", s):
            t = dt.date(int(m[2]), int(m[1]), 1)
        elif m := re.fullmatch(r"(?:(\d{1,2}) )?([a-z]+)(?: (\d{4}))?", s):
            if m[2] in AYLAR:
                y = int(m[3]) if m[3] else bugun.year
                t = dt.date(y, AYLAR.index(m[2]) + 1, int(m[1] or 1))
                if not m[3] and t > bugun:
                    t = t.replace(year=y - 1)
    except ValueError:
        return None
    return t if t and dt.date(1980, 1, 1) <= t <= bugun else None
