import unittest
from photo_rarity_rebalance import evaluate
class RebalanceTests(unittest.TestCase):
    def test_unverified_not_demoted(self):
        self.assertEqual(evaluate({"c":"chateau","sl":1},2,None),(2,2,2,2))
    def test_verified_no_fr(self):
        self.assertEqual(evaluate({"c":"chateau","sl":1},2,False),(2,1,1,1))
    def test_castle_notability(self):
        self.assertEqual(evaluate({"c":"chateau","sl":2,"mh":2},2,True),(2,2,1,1))
        self.assertEqual(evaluate({"c":"chateau","sl":3,"mh":2},2,True),(2,2,2,2))
    def test_no_photo_influence(self):
        p={"c":"lac","sl":8,"wd":"Q1"}
        self.assertEqual(evaluate(p,1,True),evaluate({**p,"img":"Photo.jpg"},1,True))
        self.assertEqual(evaluate(p,1,True),(1,1,1,2))
    def test_international_exception(self):
        self.assertEqual(evaluate({"c":"sommet","sl":10},2,False),(2,1,1,2))
    def test_no_quota_or_classic_promotion(self):
        self.assertEqual(evaluate({"c":"lac","sl":10,"wd":"Q1"},0,True),(0,0,0,0))
if __name__=="__main__":unittest.main()
