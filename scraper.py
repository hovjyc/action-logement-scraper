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
ABSENCE_CHECKS = 3
STATE_VERSION = 1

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

def fetch():
    payload = {"maxRent":None,"municipalities":[{"code":"75056","postcode":"75001"}],
               "productGuids":[PRODUCT],"searchRadiusInKm":100,"typologyCodes":[]}
    all_offers = {}
    page = 0
    total_pages = None
    total_items = None
    received_count = 0
    short_nonfinal_page = False
    while True:
        page_started = time.perf_counter()
        response = post_json(f"{API}?size={PAGE_SIZE}&page={page}", payload)
        if response.get("code") != "DEM21" or not isinstance(response.get("data"),list):
            raise RuntimeError("Réponse API inattendue : aucune mise à jour du cache.")
        if type(response.get("currentPage")) is not int or response["currentPage"] != page:
            raise RuntimeError("Pagination incohérente.")
        response_total_pages = response.get("totalPages")
        if (not isinstance(response_total_pages, int) or isinstance(response_total_pages, bool)
                or response_total_pages < 0 or response_total_pages > 100):
            raise RuntimeError("Pagination inattendue.")
        response_total_items = response.get("totalElements")
        if response_total_items is None:
            response_total_items = response.get("totalItems")
        if response_total_items is not None:
            if type(response_total_items) is not int or response_total_items < 0:
                raise RuntimeError("Nombre d'annonces inattendu.")
            if total_items is not None and response_total_items != total_items:
                raise RuntimeError("Le nombre d'annonces a changé pendant la pagination.")
            total_items = response_total_items
        if total_pages is None:
            total_pages = response_total_pages
            total_label = str(total_items) if total_items is not None else "inconnu"
            print(f"Résultats API : {total_label} annonce(s), {total_pages} page(s) au total.", flush=True)
        elif response_total_pages != total_pages:
            raise RuntimeError("Le nombre de pages a changé pendant la pagination.")
        if (total_pages == 0 and response["data"]) or (total_pages > 1 and not response["data"]):
            raise RuntimeError("Pagination incomplète.")
        if page+1 < total_pages and len(response["data"]) < PAGE_SIZE:
            short_nonfinal_page = True
        received_count += len(response["data"])
        print(f"Page {page + 1}/{total_pages} : {len(response['data'])} annonce(s) reçue(s), "
              f"{received_count} annonce(s) cumulée(s), "
              f"{time.perf_counter()-page_started:.2f} s pour la page.", flush=True)
        for offer in response["data"]:
            if not isinstance(offer, dict) or offer.get("id") is None:
                raise RuntimeError("Annonce sans identifiant pendant la pagination.")
            offer_id = str(offer["id"])
            if offer_id in all_offers:
                raise RuntimeError("Annonce en double pendant la pagination.")
            all_offers[offer_id] = offer
        if page+1 >= total_pages or total_pages == 0:
            break
        page += 1
    unique_count = len(all_offers)
    if total_items is not None and unique_count != total_items:
        raise RuntimeError("Le nombre d'annonces reçues ne correspond pas au total annoncé.")
    if total_items is None and short_nonfinal_page:
        raise RuntimeError("Page incomplète sans total annoncé pour vérifier la récupération.")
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
        or (o.get("paymentType") or {}).get("code") != "MSL"
        or rent is None or Decimal(str(rent)) <= 0 or (max_rent and Decimal(str(rent)) > max_rent)):
        return None
    if (lodging.get("lodgingCategory") or {}).get("code") not in {"A","M"}:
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
            "typology":typology.get("label"),
            "residency":o["residency"].get("name",""),"available":o.get("availableAt")}

def publication_key(offer_id, publication):
    return f"{offer_id}@{publication}"


def key(o):
    return publication_key(o["id"], o["publication"])


def load_seen():
    if not STATE.exists():
        return {}
    stored = json.loads(STATE.read_text(encoding="utf-8"))
    if isinstance(stored, list) and all(isinstance(k, str) for k in stored):
        # L'ancien cache contient uniquement les références déjà signalées.
        return {k: {"missing_checks": 0, "notified": True} for k in stored}
    if (not isinstance(stored, dict) or stored.get("version") != STATE_VERSION
            or not isinstance(stored.get("offers"), dict)):
        raise ValueError("Format de seen.json inconnu.")
    seen = stored["offers"]
    for entry in seen.values():
        if (not isinstance(entry, dict) or type(entry.get("missing_checks")) is not int
                or not 0 <= entry["missing_checks"] <= ABSENCE_CHECKS
                or type(entry.get("notified")) is not bool):
            raise ValueError("État d'annonce invalide dans seen.json.")
    return seen


def save_seen(seen):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": STATE_VERSION, "offers": seen},
                              indent=2, sort_keys=True)+"\n", encoding="utf-8")
    tmp.replace(STATE)


def update_seen(seen, visible, notified):
    for k, entry in seen.items():
        if k not in visible:
            entry["missing_checks"] = min(entry["missing_checks"]+1, ABSENCE_CHECKS)
    for k in visible:
        entry = seen.setdefault(k, {"missing_checks": 0, "notified": False})
        entry["missing_checks"] = 0
        # Garder l'historique des références déjà signalées, même après un retrait.
        if k in notified:
            entry["notified"] = True


def offer_availability(seen):
    available = set()
    withdrawn = set()
    for publication, entry in seen.items():
        offer_id = publication.split("@", 1)[0]
        if entry["missing_checks"] < ABSENCE_CHECKS:
            available.add(offer_id)
        else:
            withdrawn.add(offer_id)
    # Une annonce peut avoir plusieurs dates de publication dans l'historique.
    return available, withdrawn - available


def availability_commit_title(previous, current):
    previously_available, previously_withdrawn = previous
    available, withdrawn = current
    changes = (
        (len(available - previously_available - previously_withdrawn), "ajout"),
        (len(withdrawn & previously_available), "retrait"),
        (len(available & previously_withdrawn), "retour"),
    )
    parts = [f"{count} {label}{'s' if count > 1 else ''}" for count, label in changes if count]
    return "Annonces : " + (", ".join(parts) or "suivi de disponibilité")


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
    print(f"{len(offers)} offre(s) correspondant aux filtres ; "
          f"{len(recent)} publiée(s) du {cutoff} au {end} (7 jours calendaires).")
    print("Répartition :",dict(Counter(o["postcode"][:2] for o in offers)))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--dry-run",action="store_true",help="Requête réelle, aucun mail ni écriture.")
    args=parser.parse_args()
    filters=Filters.from_env()
    visible = set()
    offers = []
    for o in fetch():
        if o["residency"]["type"]["product"].get("guid") != PRODUCT:
            continue
        visible.add(publication_key(o["id"], o.get("startDateOfPublication")))
        if (parsed := parse(o, filters.max_rent, filters)) is not None:
            offers.append(parsed)
    print(f"{len(visible)} annonce(s) de logement abordable suivie(s) dans la zone.")
    stats(offers)
    seen = load_seen()
    fresh = [o for o in offers if key(o) not in seen
             or seen[key(o)]["missing_checks"] == ABSENCE_CHECKS]
    print(f"{len(fresh)} offre(s) nouvelle(s) ou de nouveau disponible(s).")
    for o in fresh: print(summary(o)+"\n")
    if args.dry_run:
        return
    if fresh:
        email(fresh)
    previous_availability = offer_availability(seen)
    update_seen(seen, visible, {key(o) for o in fresh})
    save_seen(seen)
    if output_path := os.getenv("GITHUB_OUTPUT"):
        title = availability_commit_title(previous_availability, offer_availability(seen))
        with open(output_path, "a", encoding="utf-8") as output:
            print(f"commit_title={title}", file=output)

if __name__=="__main__":
    main()
