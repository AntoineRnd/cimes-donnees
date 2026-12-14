import unittest
from photo_title_search import title_query

class TitleSearchTests(unittest.TestCase):
    def test_inserted_words(self):
        q=title_query("Pont de la Tannerie sur le Guiers-Mort")
        self.assertEqual(q,'intitle:"Tannerie" intitle:"Guiers" intitle:"Mort"')
    def test_generic_place(self):
        self.assertIsNone(title_query("Chapelle"))
    def test_unnamed(self):
        self.assertIsNone(title_query("Col sans nom · 2537 m"))
    def test_limit(self):
        self.assertEqual(title_query("Alpha Bravo Charlie Delta Echo"),'intitle:"Alpha" intitle:"Bravo" intitle:"Charlie" intitle:"Delta"')
if __name__=="__main__":
    unittest.main()
