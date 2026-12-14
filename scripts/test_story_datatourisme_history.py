import unittest
from story_datatourisme_history import extract
class HistoricalDraftTests(unittest.TestCase):
    def test_explicit_events(self):
        d=extract("Église Saint-Martin","eglise","L'église fut construite au XVIIe siècle. L'église Saint-Martin a été restaurée en 1880.")
        self.assertEqual(d["facts"],{"construction":"au XVIIe siècle","restauration":"en 1880"})
    def test_wrong_subject_or_uncertainty(self):
        self.assertIsNone(extract("Église Saint-Martin","eglise","Le château voisin fut construit en 1700."))
        self.assertIsNone(extract("Église Saint-Martin","eglise","L'église aurait été construite en 1700."))
        self.assertIsNone(extract("Église Saint-Martin","eglise","L'église fut construite en 1700 ou 1710."))
        self.assertIsNone(extract("Église Saint-Martin","eglise","Le village est ancien. L'église fut construite en 1700."))
    def test_protection_distinction(self):
        d=extract("Château de Test","chateau","Le château est inscrit au titre des monuments historiques en 1990.")
        self.assertEqual(d["facts"],{"inscription":"en 1990"})
if __name__=="__main__":unittest.main()
