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
import re
import os
import sys
import time
from pathlib import Path
from urllib.parse import quote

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
GRUPET = ["femra", "meshkuj", "femije", "patika_femra", "patika_meshkuj"]
KOMANDAT = {"/femra": "femra", "/meshkuj": "meshkuj", "/femije": "femije", "/femijet": "femije",
            "/patikafemra": "patika_femra", "/patikameshkuj": "patika_meshkuj"}

EMRAT_GRUPEVE = {"femra": "FEMRA", "meshkuj": "MESHKUJ", "femije": "FËMIJË",
                 "patika_femra": "PATIKA FEMRA", "patika_meshkuj": "PATIKA MESHKUJ"}

# Kepucet (patika, cizme, sandale...) shkojne te grupet e patikave
KEPUCE_RE = re.compile(r"обувк|чевл|чизм|патик|сандал|папуч|shoe|footwear|trainer|sneaker|\bboots?\b|"
                       r"ankle boot|sandal|loafer|heel|mule|ballet|slipper|clog|espadrille|moccasin|flip.?flop", re.I)


# Kepuce futbolli / basketbolli - nuk dergohen
JO_SPORT_RE = re.compile(
    r"копачк|kopa[čc]k|фудбал|fudbal|football|soccer|futsal|кошарк|ko[šs]ark|basketball|"
    r"\b(?:FG|TF|IC|SG|AG|MG|TT|FxG|IN)\b|predator|mercurial|phantom|tiempo|\bcopa\b|crazyfast|\bf50\b|"
    r"\bfuture\s*(?:\d|ultimate|match|play|pro)|\bultra\s*(?:\d|ultimate|match|play|pro)|\bking\s*(?:ultimate|match|pro|top)|"
    r"lebron|giannis|freak|harden|curry|sabrina|\bdame\s*\d|\bkd\s*\d|\bja\s*\d|trae young|\bluka\s*\d|"
    r"\bmb\.\d|lamelo|rise\s*nitro|court\s*rider|\bgt\s*cut|\bg\.?t\.?\s*jump|zoom\s*freak|"
    # papuce, papuce plazhi / banje
    r"папуч|slipper|flip.?flop|japank|натикач|natika[čc]|\bslides?\b|чинелк|шлапк|[šs]lapk|"
    r"benassi|victori\s*one|adilette|crocs|\bclogs?\b|calm\s*slide|\bslide\b|leadcat|popcat|cozy|\bkazny\b", re.I)


def eshte_sport_i_panevojshem(teksti):
    return bool(teksti) and bool(JO_SPORT_RE.search(teksti))


def eshte_kepuce(teksti):
    return bool(teksti) and "bootcut" not in teksti.lower() and bool(KEPUCE_RE.search(teksti))

ZBRITJA_MIN = int(os.environ.get("ZBRITJA_MIN") or 0)  # p.sh. 30 = vetem mbi 30%
MAX_PER_GRUP = int(os.environ.get("MAX_PER_GRUP") or 40)

# Nisje me dore: dergo patikat qe jane TASH ne zbritje brenda ketij cmimi (p.sh. 1000-1500)
CMIMI_MIN = float(os.environ.get("CMIMI_MIN") or 0)
CMIMI_MAX = float(os.environ.get("CMIMI_MAX") or 0)
MAX_KERKESE = 100  # maksimum per grup ne nje kerkese  # sa produkte me foto per grup ne nje kontrollim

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
    "categories_list", "feature_set", "rms_class_name", "rms_subclass_name",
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
                            "_masat": "zara",
                            "_grupi": grupi,
                            "_kat": f"{c.get('familyName') or ''} {c.get('subfamilyName') or ''}",
                        })
                    except (KeyError, TypeError, IndexError):
                        continue
        time.sleep(1.5)
    return dalja


# ---------------------------------------------------------------------------
# Bershka, Pull&Bear (Inditex) - kategorite e zbritjeve gjenden vete sipas emrit
# ---------------------------------------------------------------------------

INDITEX = [
    {"emri": "Bershka", "index": "BERSHKA_MK", "base": "https://www.bershka.com",
     "store": 45009579, "catalog": 40259554},
    {"emri": "Pull&Bear", "index": "PULLBEAR_MK", "base": "https://www.pullandbear.com",
     "store": 25009479, "catalog": 20309459},
]
SALE_RE = re.compile(r"намал|попуст|распродаж|акциск|aкциск|sale|special price", re.I)
JO_SALE_RE = re.compile(r"combo|mix\s*&\s*match|измешајте", re.I)


def _grupi_nga_top(emri):
    e = emri.upper()
    if "ЖЕН" in e or "WOMAN" in e or "DONNA" in e:
        return "femra"
    if "МАЖ" in e or "MAN" in e:
        return "meshkuj"
    if "ДЕЦ" in e or "ДЕТ" in e or "KIDS" in e:
        return "femije"
    return None


def inditex_produktet(cfg):
    s = requests.Session()
    s.headers.update(ZARA_HEADERS)
    s.headers["Referer"] = f"{cfg['base']}/mk/"
    q = "languageId=-56&appId=1"
    api = f"{cfg['base']}/itxrest/3/catalog/store/{cfg['store']}/{cfg['catalog']}"
    r = s.get(f"{cfg['base']}/itxrest/2/catalog/store/{cfg['store']}/{cfg['catalog']}/category?{q}&typeCatalog=1",
              timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"{cfg['emri']} kategorite: HTTP {r.status_code}")

    # gjej kategorite e zbritjeve (gjethet) nen FEMRA / MESHKUJ / FEMIJE
    kategori = []

    def walk(cats, grupi, ne_sale):
        for c in cats or []:
            emri = c.get("name") or ""
            sale = ne_sale or (bool(SALE_RE.search(emri)) and not JO_SALE_RE.search(emri))
            nen = c.get("subcategories") or []
            if nen:
                walk(nen, grupi, sale)
            elif sale and not JO_SALE_RE.search(emri):
                kategori.append((c["id"], grupi))

    for top in r.json().get("categories") or []:
        g = _grupi_nga_top(top.get("name") or "")
        if g:
            walk(top.get("subcategories"), g, False)

    ids_grupi = {}
    for cat_id, grupi in kategori:
        rr = s.get(f"{api}/category/{cat_id}/product?{q}&showProducts=false", timeout=30)
        if rr.status_code == 200:
            for pid in rr.json().get("productIds") or []:
                ids_grupi.setdefault(pid, grupi)
        time.sleep(0.5)

    dalja = []
    ids = list(ids_grupi)
    for i in range(0, len(ids), 30):
        pjesa = ids[i:i + 30]
        rr = s.get(f"{api}/productsArray?productIds={'%2C'.join(map(str, pjesa))}&{q}", timeout=30)
        if rr.status_code != 200:
            continue
        for pr in rr.json().get("products") or []:
            try:
                c = (pr.get("bundleProductSummaries") or [pr])[0]
                det = c.get("detail") or {}
                colors = det.get("colors") or []
                price = old = None
                masat = []
                for col in colors[:1]:
                    for sz in col.get("sizes") or []:
                        if sz.get("oldPrice") and sz.get("price"):
                            price, old = float(sz["price"]) / 100, float(sz["oldPrice"]) / 100
                        if sz.get("isBuyable"):
                            masat.append(sz.get("name"))
                if not price or not old:
                    continue
                img = None
                for xm in det.get("xmedia") or []:
                    for it in xm.get("xmediaItems") or []:
                        for m in it.get("medias") or []:
                            u = (m.get("extraInfo") or {}).get("deliveryUrl")
                            if u and not img:
                                img = u
                url = f"{cfg['base']}/mk/{pr.get('productUrl')}.html" if pr.get("productUrl") else None
                dalja.append({
                    "objectID": str(pr["id"]),
                    "name": pr.get("name") or c.get("name") or "",
                    "regular_price": old,
                    "final_price": price,
                    "currency": "MKD",
                    "url": url,
                    "photos": {"categoryPhoto": img},
                    "sizes": [m for m in masat if m],
                    "_grupi": ids_grupi.get(pr["id"]) or ids_grupi.get(str(pr["id"])),
                })
            except (KeyError, TypeError, ValueError, IndexError):
                continue
        time.sleep(1)
    print(f"{cfg['emri']}: {len(kategori)} kategori zbritjesh u gjetën")
    return dalja


# ---------------------------------------------------------------------------
# New Yorker (katalogu per Maqedonine - shitet vetem ne dyqane)
# ---------------------------------------------------------------------------

NY_API = "https://api.newyorker.de/csp/products/public/query"


def newyorker_produktet():
    s = requests.Session()
    s.headers.update({"User-Agent": ZARA_HEADERS["User-Agent"], "Accept": "application/json",
                      "Origin": "https://www.newyorker.de", "Referer": "https://www.newyorker.de/"})
    dalja, pare = [], set()
    for gender, grupi in (("FEMALE", "femra"), ("MALE", "meshkuj")):
        offset = 0
        while True:
            r = s.get(NY_API, params={"limit": 100, "offset": offset, "filters[country]": "mk",
                                      "filters[gender]": gender, "filters[sale]": "true"}, timeout=30)
            if r.status_code != 200:
                raise RuntimeError(f"New Yorker: HTTP {r.status_code}")
            j = r.json()
            items = j.get("items") or []
            for it in items:
                emri = ""
                for d in it.get("descriptions") or []:
                    if d.get("language") == "EN":
                        emri = d.get("description") or ""
                for v in it.get("variants") or []:
                    try:
                        orig, cur = float(v["original_price"]), float(v["current_price"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    if not (0 < cur < orig):
                        continue
                    pid, vid = v.get("product_id") or it.get("id"), v.get("id")
                    key = f"{pid}-{vid}"
                    if key in pare:
                        continue
                    pare.add(key)
                    imgs = v.get("images") or []
                    img = (f"https://api.newyorker.de/csp/images/image/public/{imgs[0]['key']}?res=mid"
                           if imgs and imgs[0].get("key") else None)
                    dalja.append({
                        "objectID": key,
                        "name": emri,
                        "regular_price": orig,
                        "final_price": cur,
                        "currency": v.get("currency") or "MKD",
                        "url": f"https://www.newyorker.de/mk/products/detail/{pid}/{vid}",
                        "photos": {"categoryPhoto": img},
                        "sizes": [z.get("size_name") for z in v.get("sizes") or [] if z.get("size_name")],
                        "_grupi": grupi,
                        "_kat": it.get("maintenance_group") or "",
                    })
            offset += len(items)
            if not items or offset >= (j.get("totalCount") or 0):
                break
            time.sleep(0.5)
    return dalja


# ---------------------------------------------------------------------------
# Sport Vision, Sport Reality (vetem kepucet) - faqet listojne cmimin e vjeter dhe te ri
# ---------------------------------------------------------------------------

SPORT_DYQANE = [
    {"emri": "Sport Vision", "index": "SPORTVISION_MK", "base": "https://www.sportvision.mk",
     "lista": [("/mk/obuvki/maski+unisex/vozrasni", "patika_meshkuj"),
               ("/mk/obuvki/unisex+zenski/vozrasni", "patika_femra")]},
    {"emri": "Sport Reality", "index": "SPORTREALITY_MK", "base": "https://www.sportreality.mk",
     "lista": [("/mk/obuvki/maski+unisex/vozrasni", "patika_meshkuj"),
               ("/mk/obuvki/zenski+unisex/vozrasni", "patika_femra")]},
    {"emri": "Buzz", "index": "BUZZ_MK", "base": "https://www.buzzsneakers.mk",
     "lista": [("/mk/obuvki/za-mazi+unisex/za-vozrasni", "patika_meshkuj"),
               ("/mk/obuvki/za-zeni+unisex/za-vozrasni", "patika_femra")]},
]
_ATTR_RE = re.compile(r'data-(product[a-zA-Z]*)="([^"]*)"')


def _cmimi(t):
    t = (t or "").strip().replace(".", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return 0.0


def sport_produktet(cfg):
    s = requests.Session()
    s.headers.update({"User-Agent": ZARA_HEADERS["User-Agent"], "Accept-Language": "mk,en;q=0.8"})
    dalja, pare = [], set()
    for path, grupi in cfg["lista"]:
        for faqja in range(1, 151):
            url = f"{cfg['base']}{path}" + (f"/page-{faqja}" if faqja > 1 else "") + "?sort=discountDesc&limit=48"
            r = s.get(url, timeout=30)
            if r.status_code == 404:
                break
            if r.status_code != 200:
                raise RuntimeError(f"{cfg['emri']}: HTTP {r.status_code}")
            pjeset = r.text.split('data-productposition="')[1:]
            ids = re.findall(r'data-productid="([^"]+)"', r.text, re.I)
            if faqja == 1 and not ids:
                titulli = re.search(r"<title>([^<]*)", r.text)
                print(f"{cfg['emri']}: faqja pa produkte - {r.url} ({len(r.text)} bajt, "
                      f"titulli: {titulli.group(1).strip()[:80] if titulli else '-'})")
            if not pjeset or not ids or all(f"{i}-{grupi}" in pare for i in ids):
                break  # faqja e fundit
            pare.update(f"{i}-{grupi}" for i in ids)
            me_zbritje = 0
            for pj in pjeset:
                koka = pj[:pj.find("<")]  # atributet e kartes (vlerat mund te kene ">")
                a = {k.lower(): v for k, v in _ATTR_RE.findall(koka)}
                cmimi, vjeter = _cmimi(a.get("productprice")), _cmimi(a.get("productprevprice"))
                if not (0 < cmimi < vjeter) or not a.get("productid"):
                    continue
                me_zbritje += 1
                href = re.search(r'href="(https?://[^"]+)"', pj)
                img = re.search(r'(?:data-original-img|src)="(/files/[^"]+)"', pj)
                dalja.append({
                    "objectID": f"{a['productid']}-{grupi}",
                    "name": html.unescape(a.get("productname") or "").strip(),
                    "regular_price": vjeter,
                    "final_price": cmimi,
                    "currency": "MKD",
                    "url": href.group(1) if href else None,
                    "photos": {"categoryPhoto": cfg["base"] + img.group(1) if img else None},
                    "sizes": [],
                    "_masat": "nbshop",
                    "_grupi": grupi,
                    "_sport": f"{a.get('productcat') or ''} {a.get('productcatbread') or ''}",
                })
            if not me_zbritje:
                break  # renditur sipas zbritjes: s'ka me zbritje me tutje
            time.sleep(0.7)
    return dalja


# ---------------------------------------------------------------------------
# Office Shoes (officeshoes.mk) - faqja e listes, renditur sipas zbritjes
# ---------------------------------------------------------------------------
OFFICE_LISTA = [("/obuvki-maski-obuuvki/2/48/discount_desc", "patika_meshkuj"),
                ("/obuvki-zenski-obuvki/1/48/discount_desc", "patika_femra")]


def officeshoes_produktet():
    s = requests.Session()
    s.headers.update({"User-Agent": ZARA_HEADERS["User-Agent"], "Accept-Language": "mk,en;q=0.8"})
    dalja = []
    for path, grupi in OFFICE_LISTA:
        # ?page=N kthen te gjitha faqet 0..N njeheresh, renditur sipas zbritjes
        r = s.get("https://www.officeshoes.mk" + path, params={"page": 40}, timeout=90)
        if r.status_code != 200:
            raise RuntimeError(f"Office Shoes: HTTP {r.status_code}")
        if True:
            kartat = re.split(r'<article\s+id="proid-', r.text)[1:]
            me_zbritje = 0
            for k in kartat:
                pid = k[:k.find('"')]
                old = re.search(r'data-old="([\d.,]+)"', k)
                new = re.search(r'<span class="price"[^>]*>\s*([\d.,]+)', k)
                if not old or not new:
                    continue
                vjeter = _cmimi(old.group(1).replace(".", ",")) if "," not in old.group(1) else _cmimi(old.group(1))
                cmimi = _cmimi(new.group(1))
                if not (0 < cmimi < vjeter):
                    continue
                me_zbritje += 1
                a = re.search(r'<a href="([^"]+)" title="([^"]*)" class="send-search"', k)
                img = re.search(r'<img src="([^"]+)"[^>]*class="[^"]*product_item_img', k)
                if not a:
                    continue
                dalja.append({
                    "objectID": f"{pid}-{grupi}",
                    "name": html.unescape(a.group(2)).strip(),
                    "regular_price": vjeter, "final_price": cmimi, "currency": "MKD",
                    "url": quote("https://" + a.group(1).split("://", 1)[-1], safe=":/?=&%#"),
                    "photos": {"categoryPhoto": img.group(1) if img else None},
                    "sizes": list(dict.fromkeys(re.findall(r'name="size"\s+value="([^"]+)"', k))),
                    "_grupi": grupi, "_sport": a.group(1),
                })
            if not kartat:
                raise RuntimeError("Office Shoes: s'u gjeten produkte")
    return dalja


# ---------------------------------------------------------------------------
# Ananas (ananas.mk) - te dhenat jane brenda faqes (Next.js)
# ---------------------------------------------------------------------------
ANANAS_LISTA = [("/kategorii/moda/maski-obuvki", "patika_meshkuj"),
                ("/kategorii/moda/zenski-obuvki", "patika_femra")]
_ANANAS_MARK = 'window[Symbol.for("InstantSearchInitialResults")] = '


def _ananas_hits(teksti):
    i = teksti.find(_ANANAS_MARK)
    if i < 0:
        return [], 0
    data, _ = json.JSONDecoder().raw_decode(teksti, i + len(_ANANAS_MARK))
    hits, faqet = [], 1
    for v in data.values():
        for res in (v.get("results") or []):
            hits.extend(res.get("hits") or [])
            faqet = max(faqet, int(res.get("nbPages") or 1))
    return hits, faqet


def ananas_produktet():
    s = requests.Session()
    s.headers.update({"User-Agent": ZARA_HEADERS["User-Agent"], "Accept-Language": "mk,en;q=0.8"})
    dalja = []
    for path, grupi in ANANAS_LISTA:
        faqet = 1
        faqja = 0
        while faqja < min(faqet, 40):
            r = s.get("https://ananas.mk" + path, params={"page": faqja + 1} if faqja else None, timeout=40)
            if r.status_code != 200:
                raise RuntimeError(f"Ananas: HTTP {r.status_code}")
            hits, faqet = _ananas_hits(r.text)
            if faqja == 0 and not hits:
                raise RuntimeError("Ananas: s'u gjeten produkte ne faqe")
            for h in hits:
                pr = h.get("product") or {}
                cmimi, vjeter = float(h.get("price") or 0), float(h.get("basePrice") or 0)
                if not (h.get("onSale") and 0 < cmimi < vjeter) or not h.get("onStock", True):
                    continue
                emri = pr.get("name") or ""
                dalja.append({
                    "objectID": f"{h.get('objectID')}-{grupi}",
                    "name": emri,
                    "regular_price": vjeter, "final_price": cmimi, "currency": "MKD",
                    "url": f"https://ananas.mk/proizvod/{pr.get('slug')}/{h.get('objectID')}",
                    "photos": {"categoryPhoto": ("https://static.ananas.rs" + pr["coverImageUrl"])
                               if pr.get("coverImageUrl") else None},
                    "sizes": [], "_grupi": grupi, "_masat": "ananas",
                    "_merchant": (h.get("merchant") or {}).get("id"),
                    "_sport": " ".join(pr.get("categoryNames") or []),
                })
            faqja += 1
            time.sleep(0.5)
    return dalja


# ---------------------------------------------------------------------------
# Masat / numrat - merren vetem per produktet qe dergohen
# ---------------------------------------------------------------------------
_HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/124.0 Safari/537.36", "Accept-Language": "mk,en;q=0.8"}
_ANANAS_GQL = ("query GetVariations($groupId: String!, $merchantId: Int!) { getVariations(groupId: $groupId, "
               "merchantId: $merchantId) { ... on ColorVariation { key items { merchantInventoryIds } } "
               "... on TextVariation { key items { merchantInventoryIds content } } "
               "... on MeasurementVariation { key items { merchantInventoryIds value unit } } } }")


def _masat_zara(p):
    url = p["url"] + ("&" if "?" in p["url"] else "?") + "ajax=true"
    r = requests.get(url, headers=dict(ZARA_HEADERS, Accept="application/json"), timeout=20)
    if r.status_code != 200:
        return []
    prod = r.json().get("product") or {}
    colors = (prod.get("detail") or {}).get("colors") or []
    v1 = re.search(r"v1=(\d+)", p["url"])
    col = next((c for c in colors if v1 and str(c.get("productId")) == v1.group(1)), colors[0] if colors else {})
    dalja = []
    for z in col.get("sizes") or []:
        if z.get("availability") in ("in_stock", "low_on_stock"):
            emri = re.sub(r"^EU\s*", "", str(z.get("name") or "")).split(" (")[0].strip()
            if emri:
                dalja.append(emri)
    return dalja


def _masat_nbshop(p):
    r = requests.get(p["url"], headers=_HDR, timeout=20)
    i = r.text.find("product-attributes list-inline")
    if r.status_code != 200 or i < 0:
        return []
    seg = r.text[i:r.text.find("</ul>", i)]
    dalja = []
    for li in re.split(r"<li\s", seg)[1:]:
        klasa = re.search(r'class="([^"]*)"', li)
        if klasa and "disabled" in klasa.group(1):
            continue
        m = re.search(r'class="eur-size"[^>]*>([^<]+)', li) or re.search(r'data-productsize-name="([^"]+)"', li)
        if m and m.group(1).strip():
            dalja.append(html.unescape(m.group(1).strip()))
    return dalja


def _masat_ananas(p):
    r = requests.get(p["url"], headers=_HDR, timeout=25)
    g = re.search(r'groupId\\?"\s*:\s*\\?"([0-9a-f-]{36})', r.text)
    if not g or not p.get("_merchant"):
        return []
    r = requests.post("https://api.ananas.rs/graphql-gateway/public", timeout=20, headers={
        "content-type": "application/json", "accept-language": "mk", "x-ananas-market": "MK",
        "x-source-app": "ananas-customer-app-v2/v2.20.2", "origin": "https://ananas.mk",
        "referer": "https://ananas.mk/", "user-agent": _HDR["User-Agent"], "accept": "*/*"},
        data=json.dumps({"query": _ANANAS_GQL, "operationName": "GetVariations",
                         "variables": {"groupId": g.group(1), "merchantId": int(p["_merchant"])}}))
    if r.status_code != 200 or not r.text.lstrip().startswith("{"):
        raise RuntimeError(f"GraphQL HTTP {r.status_code}: {r.text[:120]!r}")
    vars_ = ((r.json().get("data") or {}).get("getVariations")) or []
    oid = int(str(p["objectID"]).split("-")[0])
    ngjyra = None
    for v in vars_:
        if v.get("key") == "Color":
            for it in v.get("items") or []:
                if oid in (it.get("merchantInventoryIds") or []):
                    ngjyra = set(it["merchantInventoryIds"])
    dalja = []
    for v in vars_:
        if v.get("key") == "Color":
            continue
        for it in v.get("items") or []:
            ids = set(it.get("merchantInventoryIds") or [])
            if ngjyra is None or ids & ngjyra:
                emri = it.get("content") or f"{it.get('value') or ''}{it.get('unit') or ''}"
                if emri:
                    dalja.append(str(emri))
    return dalja


_MASAT_FN = {"zara": _masat_zara, "nbshop": _masat_nbshop, "ananas": _masat_ananas}
_RENDI = {k: i for i, k in enumerate(["XXS", "XS", "S", "M", "L", "XL", "XXL", "2XL", "XXXL", "3XL", "4XL"])}


def _rendit_masat(masat):
    def celesi(m):
        t = str(m).strip().upper()
        if t in _RENDI:
            return (0, _RENDI[t], t)
        n = re.match(r"(\d+(?:[.,]\d+)?)", t)
        if n:
            return (1, float(n.group(1).replace(",", ".")), t)
        return (2, 0, t)
    unike = list(dict.fromkeys(str(m).strip() for m in masat if str(m).strip()))
    return sorted(unike, key=celesi)


def plotso_masat(p):
    if not p.get("sizes") and p.get("_masat") in _MASAT_FN and not DRY_RUN:
        try:
            p["sizes"] = _MASAT_FN[p["_masat"]](p)
        except Exception as e:  # mos e ndal dergimin per shkak te masave
            print(f"Masat {p.get('_marka')}: {e}")
            p["sizes"] = []
        time.sleep(0.3)
    p["sizes"] = _rendit_masat(x if isinstance(x, str) else (x.get("name") if isinstance(x, dict) else str(x))
                               for x in (p.get("sizes") or []) if x)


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
               text=f"✅ Ky grup tash merr njoftimet për: {EMRAT_GRUPEVE.get(grupi, grupi)}.\n"
                    f"Njoftimet vijnë sa herë që del diçka e re në zbritje.")
        elif cmd in ("/start", "/help", "/ndihme"):
            tg("sendMessage", chat_id=chat["id"],
               text="Shkruaj në këtë grup njërën nga komandat:\n/femra\n/meshkuj\n/femije\n/patikafemra\n/patikameshkuj\n"
                    "dhe grupi do të marrë njoftimet për atë kategori.")


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


def caption(p):
    zbr = round(100 * (p["regular_price"] - p["final_price"]) / p["regular_price"])
    masat = "  ".join(p.get("sizes") or [])
    cur = p.get("currency") or "MKD"
    rreshtat = [
        f"🔥 <b>{html.escape(p['_marka'])}</b>  −{zbr}%",
        html.escape(p.get("name") or ""),
        f"<s>{fmt(p['regular_price'])} {cur}</s>  ➜  <b>{fmt(p['final_price'])} {cur}</b>",
    ]
    if p.get("_ulje_e_re"):
        rreshtat[0] += "  (u ul edhe më shumë)"
    if masat:
        etiketa = "👟 Numrat" if str(p.get("_grupi") or "").startswith("patika_") else "📏 Masat"
        rreshtat.append(f"{etiketa}: {html.escape(masat)}")
    rreshtat.append(f'👉 <a href="{html.escape(p["url"])}">Hape produktin</a>')
    return "\n".join(rreshtat)


def foto(p):
    ph = p.get("photos") or {}
    if isinstance(ph, dict):
        return ph.get("categoryPhoto") or ph.get("categoryPhotoBack")
    return None


def dergo_produktet(chat_id, produktet):
    """Dergon ne grupe prej 10 (album), secili me pershkrimin e vet."""
    for p in produktet:
        plotso_masat(p)
    for i in range(0, len(produktet), 10):
        pjesa = produktet[i:i + 10]
        me_foto = [p for p in pjesa if foto(p)]
        pa_foto = [p for p in pjesa if not foto(p)]
        if len(me_foto) == 1:
            p = me_foto[0]
            if not tg("sendPhoto", chat_id=chat_id, photo=foto(p), caption=caption(p), parse_mode="HTML").get("ok"):
                pa_foto.append(p)
        elif me_foto:
            media = [{"type": "photo", "media": foto(p), "caption": caption(p), "parse_mode": "HTML"}
                     for p in me_foto]
            r = tg("sendMediaGroup", chat_id=chat_id, media=json.dumps(media))
            if not r.get("ok"):
                # nese albumi deshton (p.sh. nje foto e prishur) - dergo nje nga nje
                for p in me_foto:
                    if not tg("sendPhoto", chat_id=chat_id, photo=foto(p), caption=caption(p),
                              parse_mode="HTML").get("ok"):
                        pa_foto.append(p)  # foto s'u ngarkua: dergo si tekst me link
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
    kerkuar = {"patika_femra": [], "patika_meshkuj": []}

    burimet = [dict(m, merr=lambda m=m: merr_marken(m["index"])) for m in MARKAT]
    burimet.append({"emri": "Zara", "index": "ZARA_MK", "merr": zara_produktet})
    # Bershka dhe Pull&Bear: faqet e tyre i refuzojne kerkesat nga serveret e GitHub (HTTP 403),
    # prandaj jane te ndalura.
    burimet.append({"emri": "New Yorker", "index": "NEWYORKER_MK", "merr": newyorker_produktet})
    for cfg in SPORT_DYQANE:
        burimet.append({"emri": cfg["emri"], "index": cfg["index"], "merr": lambda cfg=cfg: sport_produktet(cfg)})
    burimet.append({"emri": "Office Shoes", "index": "OFFICESHOES_MK", "merr": officeshoes_produktet})
    burimet.append({"emri": "Ananas", "index": "ANANAS_MK", "merr": ananas_produktet})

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
            if grupi in ("femra", "meshkuj"):
                kat = p.get("_kat")
                if kat is None:  # LPP (Algolia)
                    lista = [x for x in (p.get("categories_list") or []) if isinstance(x, str) and "," not in x]
                    kat = " ".join(lista + [str(p.get("feature_set") or ""), str(p.get("rms_class_name") or ""),
                                            str(p.get("rms_subclass_name") or "")])
                if eshte_kepuce(kat):
                    grupi = "patika_" + grupi
            if grupi.startswith("patika_") and eshte_sport_i_panevojshem(
                    f"{p.get('name') or ''} {p.get('_sport') or ''} {p.get('_kat') or ''}"):
                continue
            n_zbritje += 1
            key = f"{m['index']}:{p['objectID']}"
            tani[key] = fin
            grupi_i[key] = grupi
            vjeter = pare.get(key)
            if CMIMI_MAX and grupi in kerkuar and CMIMI_MIN <= fin <= CMIMI_MAX:
                kerkuar[grupi].append(dict(p, _key=key, _marka=m["emri"], _ulje_e_re=False, _zbr=zbr, _grupi=grupi))
            if baze:
                continue
            if vjeter is None or fin < vjeter:
                p["_key"] = key
                p["_marka"] = m["emri"]
                p["_ulje_e_re"] = vjeter is not None
                p["_zbr"] = zbr
                p["_grupi"] = grupi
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

    if CMIMI_MAX:
        for grupi, lista in kerkuar.items():
            chat = g["grupet"].get(grupi)
            if not chat:
                continue
            lista.sort(key=lambda p: -p["_zbr"])
            print(f"Kerkese {int(CMIMI_MIN)}-{int(CMIMI_MAX)} MKD: {len(lista)} produkte per '{grupi}'")
            tg("sendMessage", chat_id=chat,
               text=f"📋 Patika në zbritje tash me çmim {int(CMIMI_MIN)}–{int(CMIMI_MAX)} den: "
                    f"{len(lista)} gjithsej" + (f" (po dërgohen {MAX_KERKESE} me zbritjen më të madhe)"
                                                 if len(lista) > MAX_KERKESE else ""))
            dergo_produktet(chat, lista[:MAX_KERKESE])

    g["pare"] = tani
    ruaj_gjendjen(g)
    if gabime:
        print(f"Markat me gabim këtë herë: {', '.join(gabime)}")


if __name__ == "__main__":
    main()
