import datetime,unittest
from photo_commune_inventory import retry_after_seconds
class RateLimitTests(unittest.TestCase):
    def test_numeric(self):
        self.assertEqual(retry_after_seconds("600"),600)
        self.assertEqual(retry_after_seconds("30"),120)
        self.assertEqual(retry_after_seconds("900"),900)
    def test_http_date(self):
        now=datetime.datetime(2026,12,14,14,0,tzinfo=datetime.timezone.utc)
        self.assertEqual(retry_after_seconds("Mon, 14 Dec 2026 14:10:00 GMT",now),601)
    def test_unknown(self):
        self.assertEqual(retry_after_seconds(None),300)
        self.assertEqual(retry_after_seconds("invalid"),300)
if __name__=="__main__":unittest.main()
