import unittest
from photo_commune_delivery import references,key_ok
class DeliveryTests(unittest.TestCase):
    def test_map_blason_and_raster(self):
        for x in ("Blason ville.png","Location map.jpg","Carte géographique.jpg","logo.png","A.svg","../a.jpg"):
            self.assertFalse(key_ok(x),x)
        self.assertTrue(key_ok("Carte postale de la mairie.jpg"))
        self.assertTrue(key_ok("Vue de Grenoble.JPG"))
    def test_ambiguity_fails_closed(self):
        self.assertEqual(references({"status":"ambiguous_identity","candidate_files":["A.jpg"]}),[])
    def test_selected_reference_first(self):
        self.assertEqual(references({"status":"metadata_eligible","photo":{"file_key":"B.jpg"},"candidate_files":["A.jpg","B.jpg","Blason.png"]}),["B.jpg","A.jpg"])
    def test_no_license_in_pilot(self):
        self.assertEqual(references({"status":"no_eligible_licence_or_metadata","candidate_files":["A.jpg"]}),[])
if __name__=="__main__":unittest.main()
