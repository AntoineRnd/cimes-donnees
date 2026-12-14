import unittest
from photo_external_pilot import assess, choose_resource, name_evidence, diagnostic

class ExternalPilotTests(unittest.TestCase):
    def setUp(self):
        self.p={"id":"p1","name":"Pont de la Tannerie","lat":45.3,"lon":5.7}
        self.r={"Nom_du_POI":"Pont de la Tannerie","Latitude":"45,3001","Longitude":"5,7001","URI_ID_du_POI":"https://data.datatourisme.fr/1/test","Categories_de_POI":"https://www.datatourisme.fr/ontology/core#CulturalSite","Createur_de_la_donnee":"OT"}
    def test_candidate_not_photo(self):
        self.assertEqual(assess(self.p,self.r)["status"],"identity_candidate_media_unverified")
    def test_homonym_distant(self):
        self.r["Latitude"]="49.9"
        self.assertIsNone(assess(self.p,self.r))
    def test_proximity_not_enough(self):
        self.r["Nom_du_POI"]="Auberge du Village"
        self.assertIsNone(assess(self.p,self.r))
    def test_generic_place(self):
        self.assertIsNone(name_evidence("Chapelle","Chapelle"))
    def test_route_not_site(self):
        self.r["Categories_de_POI"]+="|https://www.datatourisme.fr/ontology/core#WalkingTour"
        self.assertIsNone(assess(self.p,self.r))
    def test_diagnostic_distance_does_not_promote(self):
        self.r["Latitude"]="45.309"
        self.r["Description"]="Description disponible"
        self.assertIsNone(assess(self.p,self.r))
        self.assertTrue(diagnostic(self.p,self.r)["description_present"])
    def test_diagnostic_generic_name_still_insufficient(self):
        self.p["name"]="Chapelle"
        self.r["Nom_du_POI"]="Chapelle"
        self.assertIsNone(diagnostic(self.p,self.r))
    def test_regional_resource(self):
        d={"resources":[{"title":"datatourisme-reg-naq.csv","format":"csv"},{"title":"datatourisme-reg-ara.csv","format":"csv","id":"ara"}]}
        self.assertEqual(choose_resource(d)["id"],"ara")
if __name__=="__main__":
    unittest.main()
