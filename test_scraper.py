import io
import json
import os
import unittest
from contextlib import redirect_stdout
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from scraper import parse, key, PRODUCT, fetch, Filters, summary, email, main
from unittest.mock import patch

def offer(postcode="78140", price=261.89, product=PRODUCT, nur=False):
    return {"id":58501,"guid":"offer-guid-123","startDateOfPublication":"2026-12-22",
        "totalRentAmountBaseBound":price,"isDemandUniqueNumberRequired":nur,
        "paymentType":{"code":"MSL"},"residency":{"name":"Test","type":{"product":{"guid":product}}},
        "lodging":{"municipality":{"name":"Test","postcode":postcode},
        "lodgingCategory":{"code":"A"},"lodgingTypology":{"label":"T1"},"area":12.8}}
class TestMonitor(unittest.TestCase):
    def test_inclusion(self): self.assertEqual(parse(offer(),600)["rent"],261.89)
    def test_listing_url_in_summary(self):
        parsed=parse(offer(),600)
        url="https://logement-actionlogement.fr/search/detail/offer-guid-123"
        self.assertEqual(parsed["url"],url)
        self.assertIn(url,summary(parsed))
    @patch("scraper.post_json")
    def test_listing_url_in_email(self,post):
        post.return_value={"id":"email-id"}
        parsed=parse(offer(),600)
        with patch.dict(os.environ,{"RESEND_API_KEY":"test-key","EMAIL_TO":"test@example.com"}):
            email([parsed])
        self.assertIn(parsed["url"],post.call_args.args[1]["text"])
    def test_default_filters_are_unrestricted(self):
        with patch.dict(os.environ, {}, clear=True):
            f=Filters.from_env()
        self.assertEqual(f, Filters())
        self.assertIsNotNone(parse(offer(postcode="27400",price=1200),f.max_rent,f))
    def test_limit(self):
        self.assertIsNotNone(parse(offer(price=600),600))
        self.assertIsNone(parse(offer(price=600.01),600))
    def test_optional_department_filter(self):
        departments=frozenset({"75","77","78","91","92","93","94","95"})
        self.assertIsNone(parse(offer(postcode="27400"),600,Filters(departments=departments)))
    def test_type(self):
        self.assertIsNone(parse(offer(product="other"),600))
        self.assertIsNone(parse(offer(nur=True),600))
    def test_affordable_category_remains_required(self):
        o=offer()
        o["lodging"]["lodgingCategory"]={"code":"X"}
        self.assertIsNone(parse(o,0,Filters()))
    def test_republication(self):
        o=parse(offer(),600)
        self.assertNotEqual(key(o),key({**o,"publication":"2026-12-23"}))
    @patch("scraper.post_json")
    def test_pagination(self,post):
        post.side_effect=[{"code":"DEM21","currentPage":0,"totalPages":2,"totalItems":2,"data":[offer()]},
            {"code":"DEM21","currentPage":1,"totalPages":2,"totalItems":2,"data":[{**offer(),"id":2}]}]
        self.assertEqual(len(fetch()),2)
        self.assertEqual(post.call_count, 2)
    @patch("scraper.PAGE_SIZE", 1)
    @patch("scraper.post_json")
    def test_pagination_without_item_total(self, post):
        post.side_effect = [
            {"code": "DEM21", "currentPage": 0, "totalPages": 2, "data": [offer()]},
            {"code": "DEM21", "currentPage": 1, "totalPages": 2, "data": [{**offer(), "id": 2}]},
        ]
        self.assertEqual(len(fetch()), 2)
        self.assertEqual(post.call_count, 2)
    def test_departments(self):
        f=Filters(departments=frozenset({"92"}))
        self.assertIsNone(parse(offer(),600,f))
        self.assertIsNotNone(parse(offer(postcode="92140"),600,f))
    def test_unlimited_rent(self):
        self.assertIsNotNone(parse(offer(price=1200),0))
    def test_surface(self):
        self.assertIsNone(parse(offer(),600,Filters(min_surface=Decimal("13"))))
        self.assertIsNotNone(parse(offer(),600,Filters(min_surface=Decimal("12.8"))))
    def test_room_bounds(self):
        self.assertIsNone(parse(offer(),600,Filters(min_rooms=2)))
        o=offer()
        o["lodging"]["lodgingTypology"]={"code":"T3","label":"T3"}
        self.assertIsNone(parse(o,600,Filters(max_rooms=2)))
        self.assertIsNotNone(parse(o,600,Filters(min_rooms=2,max_rooms=3)))
    def test_t1bis(self):
        o=offer()
        o["lodging"]["lodgingTypology"]={"code":"T1P","label":"T1'"}
        self.assertIsNotNone(parse(o,600,Filters(max_rooms=1,typologies=frozenset({"T1BIS"}))))
        self.assertIsNone(parse(o,600,Filters(typologies=frozenset({"T1"}))))
    def test_t5_plus(self):
        o=offer()
        o["lodging"]["lodgingTypology"]={"code":"T6"}
        self.assertIsNotNone(parse(o,600,Filters(typologies=frozenset({"T5"}))))
        self.assertIsNone(parse(o,600,Filters(max_rooms=5)))
    def test_env(self):
        with patch.dict(os.environ, {"FILTER_DEPARTMENTS":"75, 92","FILTER_MAX_RENT":"0","FILTER_MIN_ROOMS":"1","FILTER_MAX_ROOMS":"2","FILTER_MIN_SURFACE":"20.5","FILTER_TYPOLOGIES":"T1,T1BIS"},clear=True):
            f=Filters.from_env()
            self.assertEqual(f, Filters(0,frozenset({"75","92"}),1,2,Decimal("20.5"),frozenset({"T1","T1BIS"})))
        with patch.dict(os.environ, {"FILTER_DEPARTMENTS":"69"},clear=True):
            with self.assertRaises(ValueError): Filters.from_env()
        with patch.dict(os.environ, {"FILTER_MIN_ROOMS":"3","FILTER_MAX_ROOMS":"2"},clear=True):
            with self.assertRaises(ValueError): Filters.from_env()
        with patch.dict(os.environ, {},clear=True):
            self.assertEqual(Filters.from_env(),Filters())
    @patch("scraper.post_json")
    def test_unlimited_api(self,post):
        post.return_value={"code":"DEM21","currentPage":0,"totalPages":0,"data":[]}
        self.assertEqual(fetch(),[])
        self.assertIsNone(post.call_args.args[1]["maxRent"])


def api_page(offers, current=0, pages=1, total=None):
    return {"code": "DEM21", "currentPage": current, "totalPages": pages,
            "totalElements": len(offers) if total is None else total, "data": offers}


class TestAvailability(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.state = Path(directory) / "seen.json"
        self.enterContext(patch("scraper.STATE", self.state))
        self.post = self.enterContext(patch("scraper.post_json"))
        self.send = self.enterContext(patch("scraper.email"))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.offer = offer()
        self.reference = key(parse(self.offer, 0))

    def run_monitor(self, offers=(), filters=None, dry_run=False, responses=None, github_output=None):
        self.send.reset_mock()
        self.post.reset_mock()
        if responses is None:
            responses = [api_page(list(offers), pages=1 if offers else 0)]
        self.post.side_effect = responses
        argv = ["scraper.py", "--dry-run"] if dry_run else ["scraper.py"]
        env = dict(filters or {})
        if github_output is not None:
            env["GITHUB_OUTPUT"] = str(github_output)
        with patch.dict(os.environ, env, clear=True), patch("sys.argv", argv):
            main()
        if not self.send.called:
            return []
        self.send.assert_called_once()
        return [key(o) for o in self.send.call_args.args[0]]

    def entries(self):
        return json.loads(self.state.read_text(encoding="utf-8"))["offers"]

    def assert_missing(self, count):
        self.assertEqual(self.entries()[self.reference]["missing_checks"], count)

    def withdraw(self):
        for count in range(1, 4):
            self.assertEqual(self.run_monitor(), [])
            self.assert_missing(count)

    def test_new_stable_withdrawn_and_available_again(self):
        self.assertEqual(self.run_monitor([self.offer]), [self.reference])
        self.assertTrue(self.entries()[self.reference]["notified"])
        self.assertEqual(self.run_monitor([self.offer]), [])
        self.assert_missing(0)
        self.withdraw()
        self.assertEqual(self.run_monitor(), [])
        self.assert_missing(3)
        self.assertEqual(self.run_monitor([self.offer]), [self.reference])
        self.assert_missing(0)
        self.assertEqual(self.run_monitor([self.offer]), [])

    def test_commit_title_follows_confirmed_withdrawal(self):
        output = self.state.with_name("github-output")
        checks = (
            ([self.offer], "1 ajout"),
            ([], "suivi de disponibilité"),
            ([self.offer], "suivi de disponibilité"),
            ([], "suivi de disponibilité"),
            ([], "suivi de disponibilité"),
            ([], "1 retrait"),
            ([self.offer], "1 retour"),
        )
        for offers, title in checks:
            with self.subTest(title=title):
                output.write_text("", encoding="utf-8")
                self.run_monitor(offers, github_output=output)
                self.assertEqual(output.read_text(encoding="utf-8"), f"commit_title=Annonces : {title}\n")

    def test_commit_title_combines_changes_using_offer_ids(self):
        self.state.write_text(json.dumps({"version": 1, "offers": {
            self.reference: {"missing_checks": 3, "notified": False},
            "1@2026-12-22": {"missing_checks": 2, "notified": False},
            "2@2026-12-22": {"missing_checks": 2, "notified": False},
        }}), encoding="utf-8")
        republished = {**self.offer, "startDateOfPublication": "2026-12-23"}
        offers = [republished, {**republished, "id": 2}, {**self.offer, "id": 3}, {**self.offer, "id": 4}]
        output = self.state.with_name("github-output")
        self.assertEqual(self.run_monitor(offers, {"FILTER_MAX_RENT": "200"}, github_output=output), [])
        self.assertEqual(output.read_text(encoding="utf-8"), "commit_title=Annonces : 2 ajouts, 1 retrait, 1 retour\n")

    def test_short_absences_reset_on_presence(self):
        self.run_monitor([self.offer])
        for duration in (1, 2, 1, 2):
            with self.subTest(duration=duration):
                for count in range(1, duration+1):
                    self.assertEqual(self.run_monitor(), [])
                    self.assert_missing(count)
                self.assertEqual(self.run_monitor([self.offer]), [])
                self.assert_missing(0)

    def test_new_publication_date(self):
        self.run_monitor([self.offer])
        republished = {**self.offer, "startDateOfPublication": "2026-12-23"}
        new_reference = key(parse(republished, 0))
        self.assertEqual(self.run_monitor([republished]), [new_reference])
        self.assertEqual(self.run_monitor([republished]), [])
        self.assertEqual(set(self.entries()), {self.reference, new_reference})
        self.assertTrue(self.entries()[self.reference]["notified"])

    def test_republication_of_filtered_offer(self):
        self.assertEqual(self.run_monitor([self.offer], {"FILTER_MAX_RENT": "200"}), [])
        republished = {**self.offer, "startDateOfPublication": "2026-12-23"}
        new_reference = key(parse(republished, 0))
        self.assertEqual(self.run_monitor([republished]), [new_reference])
        self.assertFalse(self.entries()[self.reference]["notified"])

    def test_migration_preserves_history_and_only_notifies_unknown_keys(self):
        old_reference = "42@2026-01-01"
        self.state.write_text(json.dumps([self.reference, old_reference]), encoding="utf-8")
        new_offer = {**self.offer, "id": 2}
        new_reference = key(parse(new_offer, 0))
        self.assertEqual(self.run_monitor([self.offer, new_offer]), [new_reference])
        self.assertEqual(self.entries(), {
            self.reference: {"missing_checks": 0, "notified": True},
            old_reference: {"missing_checks": 1, "notified": True},
            new_reference: {"missing_checks": 0, "notified": True},
        })
        self.assertEqual(self.run_monitor([self.offer, new_offer]), [])

    def test_migration_is_saved_without_email(self):
        self.state.write_text(json.dumps([self.reference]), encoding="utf-8")
        self.assertEqual(self.run_monitor([self.offer]), [])
        self.assertEqual(self.entries()[self.reference], {"missing_checks": 0, "notified": True})
        self.withdraw()
        self.assertEqual(self.run_monitor([self.offer]), [self.reference])

    def test_all_offers_are_tracked_and_only_matching_offers_notified(self):
        expensive = {**offer(price=900), "id": 2}
        expensive_reference = key(parse(expensive, 0))
        self.assertEqual(self.run_monitor([self.offer, expensive], {"FILTER_MAX_RENT": "600"}),
                         [self.reference])
        self.assertEqual(self.entries()[expensive_reference], {"missing_checks": 0, "notified": False})
        payload = self.post.call_args.args[1]
        self.assertEqual(payload, {"maxRent": None,
            "municipalities": [{"code": "75056", "postcode": "75001"}],
            "productGuids": [PRODUCT], "searchRadiusInKm": 100, "typologyCodes": []})
        self.assertEqual(self.post.call_count, 1)

    def test_filter_changes_do_not_change_availability(self):
        self.offer["lodging"]["lodgingTypology"] = {"code": "T3", "label": "T3"}
        self.assertEqual(self.run_monitor([self.offer]), [self.reference])
        initial_payload = self.post.call_args.args[1]
        restrictions = {"FILTER_MAX_RENT": "200", "FILTER_DEPARTMENTS": "92",
                        "FILTER_MIN_SURFACE": "20", "FILTER_MIN_ROOMS": "4",
                        "FILTER_MAX_ROOMS": "2", "FILTER_TYPOLOGIES": "T1"}
        for name, value in restrictions.items():
            with self.subTest(filter=name):
                for _ in range(3):
                    self.assertEqual(self.run_monitor([self.offer], {name: value}), [])
                    self.assert_missing(0)
                    self.assertEqual(self.post.call_args.args[1], initial_payload)
                self.assertEqual(self.run_monitor([self.offer]), [])
                self.assert_missing(0)

    def test_previously_filtered_offer_notified_only_on_actual_reappearance(self):
        restricted = {"FILTER_MAX_RENT": "200"}
        self.assertEqual(self.run_monitor([self.offer], restricted), [])
        self.assertEqual(self.entries()[self.reference], {"missing_checks": 0, "notified": False})
        self.assertEqual(self.run_monitor([self.offer]), [])
        self.withdraw()
        self.assertEqual(self.run_monitor([self.offer]), [self.reference])

    def test_reappearance_outside_filters_is_still_tracked(self):
        self.run_monitor([self.offer])
        self.withdraw()
        self.assertEqual(self.run_monitor([self.offer], {"FILTER_DEPARTMENTS": "92"}), [])
        self.assert_missing(0)
        self.assertEqual(self.run_monitor([self.offer]), [])
        self.withdraw()
        self.assertEqual(self.run_monitor([self.offer]), [self.reference])

    def test_nonmatching_fixed_criteria_do_not_hide_available_offer(self):
        self.run_monitor([self.offer])
        changed = {**self.offer, "isDemandUniqueNumberRequired": True}
        for _ in range(3):
            self.assertEqual(self.run_monitor([changed]), [])
            self.assert_missing(0)
        self.assertEqual(self.run_monitor([self.offer]), [])

    def test_presence_on_last_page_resets_absence_counter(self):
        self.run_monitor([self.offer])
        self.run_monitor()
        self.run_monitor()
        responses = [api_page([{**offer(price=900), "id": 2}], pages=2, total=2),
                     api_page([self.offer], current=1, pages=2, total=2)]
        self.assertEqual(self.run_monitor(filters={"FILTER_MAX_RENT": "600"}, responses=responses), [])
        self.assertEqual(self.post.call_count, 2)
        self.assert_missing(0)

    def test_errors_and_incomplete_pages_leave_state_intact(self):
        self.run_monitor([self.offer])
        self.run_monitor()
        self.run_monitor()
        before = self.state.read_bytes()
        first_page = api_page([{**self.offer, "id": 2}], pages=2, total=2)
        last_page = api_page([{**self.offer, "id": 3}], current=1, pages=2, total=2)
        failures = {
            "API error": [RuntimeError("HTTP 503")],
            "bad response": [{**api_page([]), "code": "ERROR"}],
            "timeout on second page": [first_page, TimeoutError()],
            "wrong page": [first_page, {**last_page, "currentPage": 0}],
            "changing page count": [first_page, {**last_page, "totalPages": 3}],
            "changing item count": [first_page, {**last_page, "totalElements": 3}],
            "empty last page": [first_page, {**last_page, "data": []}],
            "duplicate offer": [first_page, {**last_page, "data": first_page["data"]}],
            "short intermediate page without total": [
                {"code": "DEM21", "currentPage": 0, "totalPages": 2, "data": first_page["data"]},
                {"code": "DEM21", "currentPage": 1, "totalPages": 2, "data": last_page["data"]},
            ],
            "missing offer id": [api_page([{**self.offer, "id": None}])],
            "missing item": [api_page([], total=1)],
            "incomplete totalItems": [{"code": "DEM21", "currentPage": 0,
                                      "totalPages": 1, "totalItems": 2, "data": [self.offer]}],
        }
        for name, responses in failures.items():
            with self.subTest(error=name):
                with self.assertRaises((RuntimeError, TimeoutError)):
                    self.run_monitor(responses=responses)
                self.send.assert_not_called()
                self.assertEqual(self.state.read_bytes(), before)
        self.assert_missing(2)
        self.assertEqual(self.run_monitor([self.offer]), [])
        self.assert_missing(0)

    def test_dry_run_does_not_create_state_or_send_mail(self):
        output = self.state.with_name("github-output")
        self.assertEqual(self.run_monitor([self.offer], dry_run=True, github_output=output), [])
        self.assertFalse(self.state.exists())
        self.assertFalse(self.state.with_suffix(".tmp").exists())
        self.assertFalse(output.exists())

    def test_dry_run_does_not_migrate_or_update_state(self):
        self.state.write_text(json.dumps([self.reference]), encoding="utf-8")
        original = self.state.read_bytes()
        self.assertEqual(self.run_monitor([self.offer], dry_run=True), [])
        self.assertEqual(self.state.read_bytes(), original)
        self.run_monitor([self.offer])
        self.run_monitor()
        self.run_monitor()
        before = self.state.read_bytes()
        self.assertEqual(self.run_monitor(dry_run=True), [])
        self.assertEqual(self.state.read_bytes(), before)
        self.assertEqual(self.run_monitor([self.offer]), [])
        self.withdraw()
        before = self.state.read_bytes()
        self.assertEqual(self.run_monitor([self.offer], dry_run=True), [])
        self.assertEqual(self.state.read_bytes(), before)
        self.assertEqual(self.run_monitor([self.offer]), [self.reference])

    def test_email_failure_is_retried_without_losing_reappearance(self):
        self.run_monitor([self.offer])
        self.withdraw()
        before = self.state.read_bytes()
        self.send.side_effect = RuntimeError("Resend failed")
        with self.assertRaises(RuntimeError):
            self.run_monitor([self.offer])
        self.assertEqual(self.state.read_bytes(), before)
        self.send.side_effect = None
        self.assertEqual(self.run_monitor([self.offer]), [self.reference])


if __name__=="__main__":unittest.main()
