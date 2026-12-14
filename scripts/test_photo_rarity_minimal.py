import unittest
from photo_rarity_minimal import corrected
class MinimalTests(unittest.TestCase):
    def test_castle_base(self):
        p={"c":"chateau","mh":2}
        self.assertEqual(corrected(2,p,False,True,3,4.5,False)[0],1)
        self.assertEqual(corrected(2,p,False,True,3,5.25,False)[0],2)
    def test_summit_never_demoted(self):
        self.assertEqual(corrected(2,{"c":"sommet"},True,False,3,4.5,False),(2,[]))
    def test_heritage_gate(self):
        self.assertEqual(corrected(2,{"c":"eglise"},False,False,1.5,4.5,False)[0],1)
        self.assertEqual(corrected(2,{"c":"eglise"},False,None,1.5,4.5,False)[0],2)
    def test_natural_preserved(self):
        self.assertEqual(corrected(2,{"c":"cascade"},False,False,3,4.5,False)[0],2)
    def test_no_promotions(self):
        self.assertEqual(corrected(1,{"c":"chateau"},False,True,3,6,False)[0],1)
if __name__=="__main__":unittest.main()
