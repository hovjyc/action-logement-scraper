import unittest, os
from decimal import Decimal
from scraper import parse, key, PRODUCT, fetch, Filters, summary, email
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
    @patch("scraper.time.sleep")
    @patch("scraper.post_json")
    def test_pagination(self,post,_sleep):
        post.side_effect=[{"code":"DEM21","currentPage":0,"totalPages":2,"data":[offer()]},
            {"code":"DEM21","currentPage":1,"totalPages":2,"data":[{**offer(),"id":2}]}]
        self.assertEqual(len(fetch(600)),2)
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
        self.assertEqual(fetch(0),[])
        self.assertIsNone(post.call_args.args[1]["maxRent"])
if __name__=="__main__":unittest.main()
