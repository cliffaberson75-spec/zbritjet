#!/usr/bin/env python3
"""
Boti i zbritjeve - East Gate (Reserved, Mohito, House, Cropp, Sinsay, Zara)

Kontrollon shitoret online te markave per Maqedonine (mk) dhe dergon ne Telegram
cdo produkt qe sapo ka hyre ne zbritje (ose qe i eshte ulur cmimi edhe me shume),
me foto, cmimin e vjeter/te ri dhe linkun direkt te produkti.

Tri grupe: femra, meshkuj, femije.

Grupet regjistrohen vete: shtoje botin ne grup dhe shkruaj aty njeren nga komandat
    /femra    /meshkuj    /femije
Ne kontrollimin e radhes boti e mban mend ate grup.

Variablat e mjedisit (GitHub Secrets):
    TELEGRAM_BOT_TOKEN   (i detyrueshem)
    CHAT_FEMRA, CHAT_MESHKUJ, CHAT_FEMIJE   (opsionale - perndryshe me komandat me lart)
"""

import html
import json
import os
import sys
import time
from pathlib import Path

import requests

# ---------------------------------------------------------------------------
# Konfigurimi
# ---------------------------------------------------------------------------

# Markat qe ndiqen. Per te shtuar nje marke tjeter LPP, shto nje rresht ketu.
MARKAT = [
    {"emri": "Reserved", "index": "PRODUCT_RES_MK_MK", "sale": "https://www.reserved.com/mk/mk/spetsijalna-ponuda/zhena"},
    {"emri": "Mohito",   "index": "PRODUCT_MOH_MK_MK", "sale": "https://www.mohito.com/mk/mk/"},
    {"emri": "House",    "index": "PRODUCT_HOU_MK_MK", "sale": "https://www.housebrand.com/mk/mk/"},
    {"emri": "Cropp",    "index": "PRODUCT_CRO_MK_MK", "sale": "https://www.cropp.com/mk/mk/"},
    {"emri": "Sinsay",   "index": "PRODUCT_SIN_MK_MK", "sale": "https://www.sinsay.com/mk/mk/"},
]

ALGOLIA_APP = "4DBLBFMEJV"
ALGOLIA_KEY = "566e6cfa36d8f8ff321859922732bbd3"
ALGOLIA_HOSTS = [
    f"https://{ALGOLIA_APP}-dsn.algolia.net",
    f"https://{ALGOLIA_APP}-1.algolianet.com",
    f"https://{ALGOLIA_APP}-2.algolianet.com",
]
ALGOLIA_MAX = 1000  # Algolia nuk jep me shume se 1000 rezultate per nje kerkim

# Gjinia ne faqe -> grupi
GRUPI_SIPAS_GJINISE = {
    "Жена": "femra",
    "Маж": "meshkuj",
    "Девојче": "femije",
    "Момче": "femije",
}
GRUPET = ["femra", "meshkuj", "femije"]
KOMANDAT = {"/femra": "femra", "/meshkuj": "meshkuj", "/femije": "femije", "/femijet": "femije"}

ZBRITJA_MIN = int(os.environ.get("ZBRITJA_MIN") or 0)  # p.sh. 30 = vetem mbi 30%
MAX_PER_GRUP = int(os.environ.get("MAX_PER_GRUP") or 40)  # sa produkte me foto per grup ne nje kontrollim

STATE_FILE = Path(__file__).with_name("gjendja.json")

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TG = f"https://api.telegram.org/bot{TOKEN}"

DRY_RUN = os.environ.get("DRY_RUN") == "1"  # per test: s'dergon asgje

# ---------------------------------------------------------------------------
# Gjendja (cfare kemi pare deri tani)
# ---------------------------------------------------------------------------


def lexo_gjendjen():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            print("Kujdes: gjendja.json nuk u lexua, po filloj nga e para.")
    return {"pare": {}, "grupet": {}, "update_offset": 0, "filluar": False}


def ruaj_gjendjen(g):
    STATE_FILE.write_text(json.dumps(g, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


# ---------------------------------------------------------------------------
# Algolia
# ---------------------------------------------------------------------------

SESSION = requests.Session()
SESSION.headers.update({
    "X-Algolia-Application-Id": ALGOLIA_APP,
    "X-Algolia-API-Key": ALGOLIA_KEY,
    "Content-Type": "application/json",
})

FUSHAT = ",".join([
    "objectID", "name", "regular_price", "final_price", "sex", "url",
    "photos", "sizes", "sellable", "currency", "promotion",
])


def algolia_query(index, params):
    from urllib.parse import urlencode
    body = json.dumps({"params": urlencode(params)})
    err = None
    for host in ALGOLIA_HOSTS:
        try:
            r = SESSION.post(f"{host}/1/indexes/{index}/query", data=body, timeout=30)
            if r.status_code == 200:
                return r.json()
            err = f"HTTP {r.status_code}: {r.text[:200]}"
        except requests.RequestException as e:
            err = str(e)
        time.sleep(1)
    raise RuntimeError(f"Algolia {index}: {err}")


def merr_te_gjitha(index, numeric=None, depth=0, promo=True):
    """Merr te gjitha produktet ne promocion. Nese jane > 1000, i ndan sipas cmimit."""
    base = {
        "query": "",
        "attributesToRetrieve": FUSHAT,
        "attributesToHighlight": "",
        "hitsPerPage": ALGOLIA_MAX,
        "page": 0,
    }
    if promo:
        base["facetFilters"] = json.dumps(["promotion:true"])
    if numeric:
        base["numericFilters"] = json.dumps(numeric)

    r = algolia_query(index, base)
    nb = r.get("nbHits", 0)
    if nb <= ALGOLIA_MAX or depth >= 12:
        return r.get("hits", [])

    # Shume rezultate: ndaje sipas cmimit final ne dy gjysma
    lo, hi = 0, 200000
    for f in numeric or []:
        if f.startswith("final_price>="):
            lo = int(f.split(">=")[1])
        elif f.startswith("final_price<"):
            hi = int(f.split("<")[1])
    if hi - lo <= 1:
        return r.get("hits", [])
    mid = (lo + hi) // 2
    time.sleep(0.3)
    a = merr_te_gjitha(index, [f"final_price>={lo}", f"final_price<{mid}"], depth + 1, promo)
    time.sleep(0.3)
    b = merr_te_gjitha(index, [f"final_price>={mid}", f"final_price<{hi}"], depth + 1, promo)
    return a + b


def merr_marken(index):
    """Disa marka (Mohito, House) nuk e shenojne "promotion" - atehere merr krejt dhe krahaso cmimet."""
    hits = merr_te_gjitha(index)
    if not hits:
        time.sleep(0.5)
        hits = merr_te_gjitha(index, promo=False)
    return hits


# ---------------------------------------------------------------------------
# Zara (Action Sale)
# ---------------------------------------------------------------------------

ZARA_BASE = "https://www.zara.com/mk/en"
# Kategorite "ACTION SALE" te Zara per Maqedonine -> grupi
ZARA_KATEGORITE = [
    (2419724, "femra"),    # WOMAN > ACTION SALE
    (2436824, "meshkuj"),  # MAN > ACTION SALE
    (2427408, "femije"),   # KIDS > GIRL
    (2428364, "femije"),   # KIDS > BOY
    (2422254, "femije"),   # KIDS > BABY GIRL
    (2427879, "femije"),   # KIDS > BABY BOY
    (2428242, "femije"),   # KIDS > NEWBORN
]
ZARA_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": f"{ZARA_BASE}/",
}


def zara_produktet():
    """Kthen produktet e Zara ne zbritje, ne te njejtin format si Algolia."""
    s = requests.Session()
    s.headers.update(ZARA_HEADERS)
    try:
        s.get(f"{ZARA_BASE}/", timeout=30)  # merr cookies si nje vizitor
    except requests.RequestException:
        pass
    dalja, pare = [], set()
    for cat_id, grupi in ZARA_KATEGORITE:
        r = s.get(f"{ZARA_BASE}/category/{cat_id}/products?ajax=true", timeout=30)
        if r.status_code != 200:
            raise RuntimeError(f"Zara kategoria {cat_id}: HTTP {r.status_code}")
        data = r.json()
        for grp in data.get("productGroups") or []:
            for el in grp.get("elements") or []:
                for c in el.get("commercialComponents") or []:
                    try:
                        cid = c["id"]
                        if cid in pare:
                            continue
                        pare.add(cid)
                        price, old = c.get("price"), c.get("oldPrice")
                        if not price or not old:
                            continue
                        seo = c.get("seo") or {}
                        url = (f"{ZARA_BASE}/{seo.get('keyword')}-p{seo.get('seoProductId')}.html"
                               f"?v1={seo.get('discernProductId') or cid}")
                        img = None
                        colors = (c.get("detail") or {}).get("colors") or []
                        for xm in (colors[0].get("xmedia") if colors else None) or c.get("xmedia") or []:
                            if xm.get("url"):
                                img = xm["url"].replace("{width}", "750")
                                break
                        dalja.append({
                            "objectID": str(cid),
                            "name": (c.get("name") or "").capitalize(),
                            "regular_price": old / 100,
                            "final_price": price / 100,
                            "currency": "MKD",
                            "url": url,
                            "photos": {"categoryPhoto": img},
                            "sizes": [],
                            "_grupi": grupi,
                        })
                    except (KeyError, TypeError, IndexError):
                        continue
        time.sleep(1.5)
    return dalja


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------


def tg(method, **data):
    if DRY_RUN:
        print(f"[DRY_RUN] {method} {json.dumps(data, ensure_ascii=False)[:300]}")
        return {"ok": True, "result": []}
    for _ in range(5):
        try:
            r = requests.post(f"{TG}/{method}", data=data, timeout=60)
            j = r.json()
        except Exception as e:
            print(f"Telegram {method} gabim: {e}")
            time.sleep(5)
            continue
        if j.get("ok"):
            return j
        params = j.get("parameters") or {}
        if "retry_after" in params:
            time.sleep(int(params["retry_after"]) + 1)
            continue
        if "migrate_to_chat_id" in params:
            return {"ok": False, "migrate": str(params["migrate_to_chat_id"])}
        print(f"Telegram {method} refuzoi: {j.get('description')}")
        return j
    return {"ok": False}


def regjistro_grupet(g):
    """Lexon mesazhet e reja te botit; /femra, /meshkuj, /femije regjistrojne grupin."""
    for emri, env in (("femra", "CHAT_FEMRA"), ("meshkuj", "CHAT_MESHKUJ"), ("femije", "CHAT_FEMIJE")):
        v = os.environ.get(env, "").strip()
        if v:
            g["grupet"][emri] = v

    res = tg("getUpdates", offset=g.get("update_offset", 0), timeout=0,
             allowed_updates=json.dumps(["message", "my_chat_member"]))
    for u in res.get("result", []):
        g["update_offset"] = u["update_id"] + 1
        msg = u.get("message") or {}
        text = (msg.get("text") or "").strip().lower()
        chat = msg.get("chat") or {}
        if not text.startswith("/"):
            continue
        cmd = text.split()[0].split("@")[0]
        if cmd in KOMANDAT:
            grupi = KOMANDAT[cmd]
            g["grupet"][grupi] = str(chat["id"])
            print(f"Grupi '{grupi}' u regjistrua: {chat.get('title')} ({chat['id']})")
            tg("sendMessage", chat_id=chat["id"],
               text=f"✅ Ky grup tash merr njoftimet për: {grupi.upper()}.\n"
                    f"Njoftimet vijnë sa herë që del diçka e re në zbritje.")
        elif cmd in ("/start", "/help", "/ndihme"):
            tg("sendMessage", chat_id=chat["id"],
               text="Shkruaj në këtë grup njërën nga komandat:\n/femra\n/meshkuj\n/femije\n"
                    "dhe grupi do të marrë njoftimet për atë kategori.")


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


def caption(p):
    zbr = round(100 * (p["regular_price"] - p["final_price"]) / p["regular_price"])
    masat = ", ".join(p.get("sizes") or [])
    cur = p.get("currency") or "MKD"
    rreshtat = [
        f"🔥 <b>{html.escape(p['_marka'])}</b>  −{zbr}%",
        html.escape(p.get("name") or ""),
        f"<s>{fmt(p['regular_price'])} {cur}</s>  ➜  <b>{fmt(p['final_price'])} {cur}</b>",
    ]
    if p.get("_ulje_e_re"):
        rreshtat[0] += "  (u ul edhe më shumë)"
    if masat:
        rreshtat.append(f"Masat: {html.escape(masat)}")
    rreshtat.append(f'👉 <a href="{html.escape(p["url"])}">Hape produktin</a>')
    return "\n".join(rreshtat)


def foto(p):
    ph = p.get("photos") or {}
    if isinstance(ph, dict):
        return ph.get("categoryPhoto") or ph.get("categoryPhotoBack")
    return None


def dergo_produktet(chat_id, produktet):
    """Dergon ne grupe prej 10 (album), secili me pershkrimin e vet."""
    for i in range(0, len(produktet), 10):
        pjesa = produktet[i:i + 10]
        me_foto = [p for p in pjesa if foto(p)]
        pa_foto = [p for p in pjesa if not foto(p)]
        if len(me_foto) == 1:
            p = me_foto[0]
            tg("sendPhoto", chat_id=chat_id, photo=foto(p), caption=caption(p), parse_mode="HTML")
        elif me_foto:
            media = [{"type": "photo", "media": foto(p), "caption": caption(p), "parse_mode": "HTML"}
                     for p in me_foto]
            r = tg("sendMediaGroup", chat_id=chat_id, media=json.dumps(media))
            if not r.get("ok"):
                # nese albumi deshton (p.sh. nje foto e prishur) - dergo nje nga nje
                for p in me_foto:
                    tg("sendPhoto", chat_id=chat_id, photo=foto(p), caption=caption(p), parse_mode="HTML")
                    time.sleep(3)
        for p in pa_foto:
            tg("sendMessage", chat_id=chat_id, text=caption(p), parse_mode="HTML",
               disable_web_page_preview="false")
        time.sleep(4)


# ---------------------------------------------------------------------------
# Kryesorja
# ---------------------------------------------------------------------------


def main():
    if not TOKEN and not DRY_RUN:
        print("Mungon TELEGRAM_BOT_TOKEN.")
        sys.exit(1)

    g = lexo_gjendjen()
    regjistro_grupet(g)
    ruaj_gjendjen(g)

    pare = g["pare"]
    tani = {}
    te_reja = {k: [] for k in GRUPET}
    gabime = []
    grupi_i = {}

    burimet = [dict(m, merr=lambda m=m: merr_marken(m["index"])) for m in MARKAT]
    burimet.append({"emri": "Zara", "index": "ZARA_MK", "merr": zara_produktet})

    for m in burimet:
        try:
            hits = m["merr"]()
        except Exception as e:
            print(f"{m['emri']}: GABIM {e}")
            gabime.append(m["emri"])
            # mbaj produktet e vjetra te kesaj marke qe te mos dergohen prape si te reja
            for k, v in pare.items():
                if k.startswith(m["index"] + ":"):
                    tani[k] = v
            continue

        # Hera e pare qe ky dyqan funksionon: vetem mbaj mend, mos dergo
        baze = m["emri"] not in g.setdefault("burimet", [])
        if baze and g.get("filluar"):
            print(f"{m['emri']}: funksionoi për herë të parë - po i ruaj pa dërguar.")

        n_zbritje = 0
        for p in hits:
            try:
                reg, fin = float(p.get("regular_price") or 0), float(p.get("final_price") or 0)
            except (TypeError, ValueError):
                continue
            if not (reg > 0 and 0 < fin < reg) or p.get("sellable") is False or not p.get("url"):
                continue
            zbr = 100 * (reg - fin) / reg
            if zbr < ZBRITJA_MIN:
                continue
            grupi = p.get("_grupi") or GRUPI_SIPAS_GJINISE.get(p.get("sex"))
            if not grupi:
                continue
            n_zbritje += 1
            key = f"{m['index']}:{p['objectID']}"
            tani[key] = fin
            grupi_i[key] = grupi
            vjeter = pare.get(key)
            if baze:
                continue
            if vjeter is None or fin < vjeter:
                p["_key"] = key
                p["_marka"] = m["emri"]
                p["_ulje_e_re"] = vjeter is not None
                p["_zbr"] = zbr
                te_reja[grupi].append(p)
        if baze:
            g["burimet"].append(m["emri"])
        print(f"{m['emri']}: {len(hits)} në promocion, {n_zbritje} me zbritje reale")

    # Kontrollimi i pare: vetem mbaj mend, mos dergo mijera mesazhe
    if not g.get("filluar"):
        g["pare"] = tani
        g["filluar"] = True
        ruaj_gjendjen(g)
        totali = {k: 0 for k in GRUPET}
        for k in tani:
            if grupi_i.get(k) in totali:
                totali[grupi_i[k]] += 1
        print(f"Kontrollimi i parë - u ruajtën {len(tani)} produkte. {totali}")
        for grupi, chat in g["grupet"].items():
            tg("sendMessage", chat_id=chat,
               text=f"🤖 Boti filloi! Tash janë {totali.get(grupi, 0)} produkte në zbritje për "
                    f"{grupi}. Nga tani do të njoftoheni vetëm për ato që dalin rishtas në zbritje.")
        return

    for grupi in GRUPET:
        lista = te_reja[grupi]
        chat = g["grupet"].get(grupi)
        if not lista:
            continue
        if not chat:
            print(f"{len(lista)} të reja për '{grupi}', por grupi nuk është regjistruar ende.")
            # mos i sheno si te para, qe te dergohen kur te regjistrohet grupi
            for p in lista:
                key = p["_key"]
                if key in pare:
                    tani[key] = pare[key]
                else:
                    tani.pop(key, None)
            continue
        lista.sort(key=lambda p: -p["_zbr"])  # zbritjet me te medha te parat
        dergo = lista[:MAX_PER_GRUP]
        print(f"Po dërgoj {len(dergo)} (nga {len(lista)}) në grupin '{grupi}'")
        dergo_produktet(chat, dergo)
        if len(lista) > len(dergo):
            markat = sorted({p["_marka"] for p in lista[len(dergo):]})
            tg("sendMessage", chat_id=chat,
               text=f"…dhe {len(lista) - len(dergo)} produkte të tjera të reja në zbritje "
                    f"({', '.join(markat)}). Shikoni faqet e zbritjeve në web.")

    g["pare"] = tani
    ruaj_gjendjen(g)
    if gabime:
        print(f"Markat me gabim këtë herë: {', '.join(gabime)}")


if __name__ == "__main__":
    main()
