import unittest
from photo_rarity_two_levers import wiki_increment,natural_increment,proposal,lake_area_ha
class TwoLeversTests(unittest.TestCase):
    def test_formula_unchanged_below_ceiling(self):
        self.assertEqual(wiki_increment(15),0)
        self.assertAlmostEqual(wiki_increment(63),1)
        self.assertEqual(wiki_increment(1000),1)
    def test_cascade_still_needs_score(self):
        p={"n":"Cascade des Fées","c":"cascade","sl":0}
        self.assertEqual(proposal(p,1,3,False,False),(3.5,["cascade"],False))
    def test_lake_proxy(self):
        p={"n":"Lac des Aigles","c":"lac","f":"nature","p31":"Q23397","ha":100}
        self.assertEqual(natural_increment(p)[0],.5)
        self.assertEqual(natural_increment({**p,"ha":99})[0],0)
        self.assertEqual(natural_increment({**p,"p31":"Q131681"})[0],.5)
        self.assertEqual(natural_increment({**p,"n":"Retenue des Aigles"})[0],.5)
        self.assertEqual(natural_increment({**p,"ha":None})[0],0)
        self.assertEqual(natural_increment({**p,"ha":0})[0],0)
    def test_area_units(self):
        def entity(amount,unit):
            return {"claims":{"P2046":[{"rank":"normal","mainsnak":{"snaktype":"value","datavalue":{"value":{"amount":amount,"unit":"http://www.wikidata.org/entity/"+unit},"type":"quantity"}}}]}}
        self.assertEqual(lake_area_ha(entity("+1.5","Q712226")),150)
        self.assertEqual(lake_area_ha(entity("+150","Q35852")),150)
        self.assertEqual(lake_area_ha(entity("+1500000","Q25343")),150)
        self.assertIsNone(lake_area_ha(entity("+100","Q999999")))
        self.assertIsNone(lake_area_ha({}))
    def test_special_types(self):
        self.assertEqual(natural_increment({"n":"Gouffre des Aigles","c":"grotte"})[0],.5)
        self.assertEqual(natural_increment({"n":"Grotte des Aigles","c":"grotte"})[0],0)
        self.assertEqual(natural_increment({"n":"Pointe des Aigles","t2":"cap"})[0],.5)
    def test_frozen_castles_summits(self):
        self.assertFalse(proposal({"n":"Château des Aigles","c":"chateau","sl":99},1,4.2,False,False)[2])
        self.assertFalse(proposal({"n":"Mont des Aigles","c":"sommet","sl":99},1,4.2,False,True)[2])
    def test_photo_independent(self):
        p={"n":"Monument des Aigles","c":"monument","sl":63}
        self.assertEqual(proposal(p,1,3.5,False,False),proposal({**p,"img":"Photo.jpg"},1,3.5,False,False))
        self.assertTrue(proposal(p,1,3.5,False,False)[2])
if __name__=="__main__":unittest.main()
