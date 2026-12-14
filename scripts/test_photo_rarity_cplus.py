import unittest
from photo_rarity_cplus import cplus,summit_proof
class CPlusTests(unittest.TestCase):
    def test_summit_independent_of_photo_and_wiki(self):
        p={"n":"Mont des Aigles","c":"sommet"}
        proof={"bonus":1.5,"relief2km":500}
        self.assertEqual(cplus(p,1,False,proof,False)[0],2)
        self.assertEqual(cplus({**p,"img":"Photo.jpg"},1,False,proof,False),cplus(p,1,False,proof,False))
    def test_generic_and_classic_not_promoted(self):
        proof={"bonus":1.5,"relief2km":500}
        self.assertEqual(cplus({"n":"Sommet","c":"sommet"},1,False,proof,True)[0],1)
        self.assertEqual(cplus({"n":"Mont des Aigles","c":"sommet"},0,True,proof,True)[0],0)
    def test_border_correction_used(self):
        t={"n1":{"status":"ok","dominance10Bonus":1.5,"relief":{"2":500}}}
        p={"c":"sommet"}
        self.assertEqual(summit_proof("n1",p,t,{"n1":0},set())["bonus"],0)
        self.assertIsNone(summit_proof("n1",p,t,{},{"n1"}))
    def test_cultural_barrier(self):
        p={"n":"Musée du village","c":"musee","sl":8,"wd":"Q1"}
        self.assertEqual(cplus(p,1,True,None,True)[0],1)
    def test_natural_sensitivity(self):
        p={"n":"Cascade des Fées","c":"cascade","sl":3,"wd":"Q1"}
        self.assertEqual(cplus(p,1,True,None,False)[0],1)
        self.assertEqual(cplus(p,1,True,None,True)[0],2)
        self.assertEqual(cplus(p,1,None,None,True)[0],1)
    def test_castle_gate_remains(self):
        self.assertEqual(cplus({"n":"Château des Aigles","c":"chateau","sl":1},2,True,None,True)[0],1)
if __name__=="__main__":unittest.main()
