"""Public Action Logement affordable-housing monitor."""
import argparse, json, os, re, time, urllib.error, urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from decimal import Decimal
from collections import Counter

API = "https://api.logement-actionlogement.fr/api/v1/demands/public/offers-overview"
PORTAL = "https://logement-actionlogement.fr/products/classic"
DETAIL = "https://logement-actionlogement.fr/search/detail/{}"
PRODUCT = "712f4424-7590-4912-8ed8-f192b26557f8"
DEPTS = {"75","77","78","91","92","93","94","95"}
UA = "LogementAbordablePersonalMonitor/1.0 (public rental-listing availability check)"
STATE = Path(__file__).with_name("seen.json")
PAGE_SIZE = 200

def canonical_typology(value):
    value = str(value or "").strip().upper()
    if value in {"T1P", "T1'", "T1 BIS", "T1BIS"}:
        return "T1BIS"
    match = re.fullmatch(r"T([1-9][0-9]*)", value)
    if match:
        return f"T{min(int(match[1]), 5)}"
    return value

def numeric_env(name, default, number_type):
    raw = os.getenv(name, "").strip()
    value = number_type(raw if raw else default)
    if value < 0:
        raise ValueError(f"{name} doit être positif ou nul.")
    return value

@dataclass(frozen=True)
class Filters:
    max_rent: int = 0
    departments: frozenset = frozenset()
    min_rooms: int = 0
    max_rooms: int = 0
    min_surface: Decimal = Decimal(0)
    typologies: frozenset = frozenset()

    @classmethod
    def from_env(cls):
        departments = frozenset(x.strip() for x in os.getenv("FILTER_DEPARTMENTS", "").split(",") if x.strip())
        if not departments <= DEPTS:
            raise ValueError("FILTER_DEPARTMENTS : seuls les 8 départements franciliens sont couverts.")
        types = frozenset(canonical_typology(x) for x in os.getenv("FILTER_TYPOLOGIES", "").split(",") if x.strip())
        if not types <= {"T1", "T1BIS", "T2", "T3", "T4", "T5"}:
            raise ValueError("FILTER_TYPOLOGIES : utiliser T1,T1BIS,T2,T3,T4,T5.")
        filters = cls(numeric_env("FILTER_MAX_RENT", 0, int), departments,
                      numeric_env("FILTER_MIN_ROOMS", 0, int),
                      numeric_env("FILTER_MAX_ROOMS", 0, int),
                      numeric_env("FILTER_MIN_SURFACE", 0, Decimal), types)
        if filters.max_rooms and filters.min_rooms > filters.max_rooms:
            raise ValueError("FILTER_MIN_ROOMS ne peut pas dépasser FILTER_MAX_ROOMS.")
        return filters

def post_json(url, payload, headers=None):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
        headers={"Accept":"application/json","Content-Type":"application/json",
                 "User-Agent":UA, **(headers or {})}, method="POST")
    started = time.perf_counter()
    request_label = url.split("?")[-1] if "?" in url else "request"
    print(f"HTTP début : {request_label}", flush=True)
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            result = json.load(response)
            print(f"HTTP terminé : {request_label} en {time.perf_counter()-started:.2f} s", flush=True)
            return result
    except urllib.error.HTTPError as error:
        print(f"HTTP échoué : {request_label} après {time.perf_counter()-started:.2f} s (code {error.code})", flush=True)
        raise RuntimeError(f"HTTP {error.code} pour {url.split('?')[0]}. Exécution arrêtée.") from None
    except Exception:
        print(f"HTTP échoué : {request_label} après {time.perf_counter()-started:.2f} s", flush=True)
        raise

def fetch(max_rent):
    payload = {"maxRent":max_rent or None,"municipalities":[{"code":"75056","postcode":"75001"}],
               "productGuids":[PRODUCT],"searchRadiusInKm":100,"typologyCodes":[]}
    all_offers = {}
    page = 0
    total_pages = None
    received_count = 0
    while True:
        page_started = time.perf_counter()
        response = post_json(f"{API}?size={PAGE_SIZE}&page={page}", payload)
        if response.get("code") != "DEM21" or not isinstance(response.get("data"),list):
            raise RuntimeError("Réponse API inattendue : aucune mise à jour du cache.")
        if response.get("currentPage") != page:
            raise RuntimeError("Pagination incohérente.")
        response_total_pages = response.get("totalPages")
        if (not isinstance(response_total_pages, int) or isinstance(response_total_pages, bool)
                or response_total_pages < 0 or response_total_pages > 100):
            raise RuntimeError("Pagination inattendue.")
        if total_pages is None:
            total_pages = response_total_pages
            total_items = response.get("totalElements", response.get("totalItems"))
            total_label = str(total_items) if isinstance(total_items, int) else "inconnu"
            print(f"Résultats API : {total_label} annonce(s), {total_pages} page(s) au total.", flush=True)
        elif response_total_pages != total_pages:
            raise RuntimeError("Le nombre de pages a changé pendant la pagination.")
        received_count += len(response["data"])
        print(f"Page {page + 1}/{total_pages} : {len(response['data'])} annonce(s) reçue(s), "
              f"{received_count} annonce(s) cumulée(s), "
              f"{time.perf_counter()-page_started:.2f} s pour la page.", flush=True)
        for offer in response["data"]:
            all_offers[str(offer["id"])] = offer
        if page+1 >= total_pages or total_pages == 0:
            break
        page += 1
    unique_count = len(all_offers)
    print(f"Récupération terminée : {unique_count} annonce(s) distincte(s) "
          f"sur {total_pages} page(s).", flush=True)
    return list(all_offers.values())

def parse(o, max_rent, filters=None):
    filters = filters or Filters(max_rent=max_rent)
    lodging = o["lodging"]; town = lodging["municipality"]
    product = o["residency"]["type"]["product"]
    postal = str(town["postcode"])
    rent = o.get("totalRentAmountBaseBound")
    if (product.get("guid") != PRODUCT or (filters.departments and postal[:2] not in filters.departments)
        or o.get("isDemandUniqueNumberRequired") is not False
        or o.get("paymentType",{}).get("code") != "MSL"
        or rent is None or Decimal(str(rent)) <= 0 or (max_rent and Decimal(str(rent)) > max_rent)):
        return None
    if lodging.get("lodgingCategory",{}).get("code") not in {"A","M"}:
        return None
    typology = lodging.get("lodgingTypology") or {}
    raw_type = typology.get("code") or typology.get("label")
    category = canonical_typology(raw_type)
    room_match = re.fullmatch(r"T([1-9][0-9]*)", str(raw_type or "").upper().strip())
    rooms = 1 if category == "T1BIS" else (int(room_match[1]) if room_match else None)
    if filters.typologies and category not in filters.typologies:
        return None
    if filters.min_rooms and (rooms is None or rooms < filters.min_rooms):
        return None
    if filters.max_rooms and (rooms is None or rooms > filters.max_rooms):
        return None
    area = lodging.get("area")
    if filters.min_surface and (area is None or Decimal(str(area)) < filters.min_surface):
        return None
    return {"id":str(o["id"]),"guid":o["guid"],"url":DETAIL.format(o["guid"]),
            "publication":o.get("startDateOfPublication"),"city":town["name"],
            "postcode":postal,"rent":float(rent),"area":lodging.get("area"),
            "typology":lodging.get("lodgingTypology",{}).get("label"),
            "residency":o["residency"].get("name",""),"available":o.get("availableAt")}

def key(o): return o["id"]+"@"+str(o["publication"])

def summary(o):
    return (f"{o['city']} ({o['postcode']}) – {o['typology']} – {o['area']} m²\n"
            f"Loyer affiché : {o['rent']:.2f} € / mois\n"
            f"Publication : {o['publication']} | Disponible : {o['available']}\n"
            f"Résidence : {o['residency']} | Référence : {o['id']}\n"
            f"Annonce : {o['url']}")

def email(offers):
    api_key=os.environ.get("RESEND_API_KEY")
    to=os.environ.get("EMAIL_TO")
    sender=os.environ.get("EMAIL_FROM","onboarding@resend.dev")
    if not api_key or not to:
        raise RuntimeError("RESEND_API_KEY et EMAIL_TO requis. Aucun état enregistré.")
    message="\n\n".join(summary(o) for o in offers)
    message+="\n\nRechercher et candidater sur le portail : "+PORTAL
    message+="\nVérifier charges externes, critères d'éligibilité et disponibilité."
    result=post_json("https://api.resend.com/emails",
        {"from":sender,"to":[to],"subject":f"Action Logement : {len(offers)} nouvelle(s) offre(s)","text":message},
        {"Authorization":"Bearer "+api_key})
    if not result.get("id"):
        raise RuntimeError("Resend n'a pas confirmé l'envoi.")

def stats(offers):
    today=datetime.now(ZoneInfo("Europe/Paris")).date()
    cutoff=(today-timedelta(days=6)).isoformat()
    end=today.isoformat()
    recent=[o for o in offers if o["publication"] and cutoff<=o["publication"]<=end]
    print(f"{len(offers)} offre(s) visibles dans le périmètre de recherche ; "
          f"{len(recent)} publiée(s) du {cutoff} au {end} (7 jours calendaires).")
    print("Répartition :",dict(Counter(o["postcode"][:2] for o in offers)))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--dry-run",action="store_true",help="Requête réelle, aucun mail ni écriture.")
    args=parser.parse_args()
    filters=Filters.from_env()
    offers=[p for o in fetch(filters.max_rent) if (p:=parse(o,filters.max_rent,filters))]
    stats(offers)
    seen=set(json.loads(STATE.read_text(encoding="utf-8"))) if STATE.exists() else set()
    fresh=[o for o in offers if key(o) not in seen]
    print(f"{len(fresh)} offre(s) non signalée(s).")
    for o in fresh: print(summary(o)+"\n")
    if args.dry_run or not fresh:return
    email(fresh)
    seen.update(key(o) for o in fresh)
    tmp=STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(sorted(seen),indent=2)+"\n",encoding="utf-8")
    tmp.replace(STATE)

if __name__=="__main__":
    main()
