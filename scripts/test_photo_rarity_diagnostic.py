import unittest
from photo_rarity_diagnostic import wiki_sites,stored_filtered,wiki_bonus,band,historic_mh,castle
class DiagnosticTests(unittest.TestCase):
    def test_sites(self):
        sites=wiki_sites({"sitelinks":{k:{} for k in ("frwiki","enwiki","cebwiki","warwiki","svwiki","zh_min_nanwiki","commonswiki","wikidatawiki","frwikivoyage","frwikisource","specieswiki")}})
        self.assertEqual(sites,{"frwiki","enwiki","cebwiki","warwiki","svwiki","zh_min_nanwiki"})
        self.assertEqual(stored_filtered(6,sites),4)
        self.assertIsNone(wiki_sites({"missing":""}))
        self.assertIsNone(stored_filtered(5,None))
    def test_threshold(self):
        self.assertFalse(band(3.749))
        self.assertTrue(band(3.75))
        self.assertTrue(band(4.249))
        self.assertFalse(band(4.25))
        self.assertLess(wiki_bonus(25),wiki_bonus(27))
        self.assertEqual(wiki_bonus(63),3)
    def test_protected(self):
        self.assertTrue(castle({"c":"chateau"}))
        self.assertTrue(castle({"c":"monument","t2":"manoir"}))
        self.assertFalse(castle({"c":"col"}))
        self.assertEqual(historic_mh({"mh":2}),1.5)
        self.assertEqual(historic_mh({"mh":1}),.75)
if __name__=="__main__":unittest.main()
