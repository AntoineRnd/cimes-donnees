import unittest
from photo_national_batch import identity, candidates, assess

def claim(v): return {"rank":"normal","mainsnak":{"datavalue":{"value":v}}}

class NationalBatchTests(unittest.TestCase):
    def setUp(self):
        self.p={"id":"n1","n":"Château de Vizille","wd":"Q123","lat":45.0,"lon":5.0}
        self.e={"labels":{"fr":{"value":"Château de Vizille"}},"claims":{"P625":[claim({"latitude":45.0001,"longitude":5.0001,"globe":"http://www.wikidata.org/entity/Q2"})],"P18":[claim("Chateau de Vizille.jpg")]}}
    def test_identity(self): self.assertTrue(identity(self.p,self.e))
    def test_homonym(self):
        self.e["claims"]["P625"][0]["mainsnak"]["datavalue"]["value"]["latitude"]=46
        self.assertFalse(identity(self.p,self.e))
    def test_wrong_name(self):
        self.p["n"]="Autre château"
        self.assertFalse(identity(self.p,self.e))
    def test_missing_coordinates(self):
        del self.e["claims"]["P625"]
        self.assertFalse(identity(self.p,self.e))
    def test_generic_name(self):
        self.p["n"]="Chapelle"
        self.e["labels"]["fr"]["value"]="Chapelle"
        self.assertFalse(identity(self.p,self.e))
    def test_direct_and_fallback(self):
        cs=candidates(self.e,"Chateau de Vizille.jpg")
        self.assertEqual(len(cs),1)
        self.assertEqual(cs[0]["source"],"wikidata_P18")
        self.assertEqual(candidates({},"Vue.jpg")[0]["source"],"frwiki_pageimage")
    def test_no_metadata(self):
        self.assertIsNone(assess(self.p,self.e,candidates(self.e)[0],{},{}))
    def test_rejected_feedback(self):
        self.assertIsNone(assess(self.p,self.e,candidates(self.e)[0],{},{"visual_feedback":"rejected"}))
if __name__=="__main__": unittest.main()
