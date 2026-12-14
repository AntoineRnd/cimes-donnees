import unittest
from photo_pop_pilot import candidate

class PopTests(unittest.TestCase):
    def setUp(self):
        self.p={"id":"p","name":"Pont de la Tannerie"}
        self.r={"EDIF":"Pont de la Tannerie","COMMUNE":"Saint-Pierre-de-Chartreuse","Code DPT":"38","AUTP":"Photographe"}
    def test_candidate_not_approval(self):
        self.assertEqual(candidate(self.p,self.r,{"p":"Saint-Pierre-de-Chartreuse"})["status"],"candidate_identity_and_photo_rights_to_verify")
    def test_wrong_commune(self):
        self.assertIsNone(candidate(self.p,self.r,{"p":"Grenoble"}))
    def test_wrong_region(self):
        self.r["Code DPT"]="75"
        self.assertIsNone(candidate(self.p,self.r,{}))
    def test_generic_name(self):
        self.p["name"]="Pont"
        self.assertIsNone(candidate(self.p,self.r,{}))
if __name__=="__main__": unittest.main()
