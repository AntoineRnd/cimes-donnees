import unittest
from story_datatourisme_enrichment import match,uri,variants,valid,schema,check_license
class DatatourismeTests(unittest.TestCase):
    def setUp(self):
        self.p={"n":"Église Saint-Martin","c":"eglise","lat":45.0,"lon":4.0}
        self.r={"name":"Église St-Martin","types":"Place|Church","lat":"45","lon":"4","description":"Une description suffisamment longue pour identifier une piste documentaire concernant ce lieu.","producer":"Office de tourisme test","updated":"2025-01-01","sourceId":"https://data.datatourisme.fr/test/1"}
    def test_variant_and_exact(self):
        m,_=match({"n1":self.p},{"n1"},[self.r],set())
        self.assertEqual(m["n1"]["match_rule"],"normalized_variant")
        self.assertNotIn("description",m["n1"])
        m,_=match({"n1":self.p},{"n1"},[{**self.r,"name":self.p["n"]}],set())
        self.assertEqual(m["n1"]["match_rule"],"exact")
    def test_preserve_source_and_reject_ambiguity(self):
        self.assertFalse(match({"n1":self.p},{"n1"},[self.r],{self.r["sourceId"]})[0])
        self.assertFalse(match({"n1":self.p,"n2":dict(self.p)},{"n1"},[self.r],set())[0])
        self.assertFalse(match({"n1":self.p},{"n1"},[{**self.r,"types":"Place|Restaurant"}],set())[0])
        self.assertFalse(match({"n1":self.p},{"n1"},[{**self.r,"lat":"45.001"}],set())[0])
        self.assertFalse(match({"n1":self.p},{"n1"},[self.r,{**self.r,"sourceId":self.r["sourceId"]+"2"}],set())[0])
    def test_open_license_codes(self):
        for code in ("fr-lo","lov2","etalab-2.0"):
            self.assertEqual(check_license({"license":code}),code)
        for code in ("odbl","other",None):
            with self.assertRaises(ValueError):
                check_license({"license":code})
    def test_schema_metadata(self):
        self.assertEqual(schema(["Nom_du_POI","Categories_de_POI","Latitude","Longitude","Description","Createur_de_la_donnee","Date_de_mise_a_jour","URI_ID_du_POI"])["name"],"Nom_du_POI")
        self.assertFalse(valid({**self.r,"producer":""}))
        self.assertEqual(uri("http://data.datatourisme.fr/test/1"),self.r["sourceId"])
        self.assertIsNone(uri("https://data.datatourisme.fr.evil/test/1"))
        self.assertFalse(variants("Église"))
if __name__=="__main__":unittest.main()
