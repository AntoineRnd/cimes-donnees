import unittest
from story_datatourisme_drafts import factual_draft
class DatatourismeDraftTests(unittest.TestCase):
    def test_explicit_subject_year(self):
        self.assertEqual(factual_draft("Église Saint-Martin","L'église Saint-Martin fut construite en 1720.")["construction_year"],1720)
    def test_other_subject_or_event(self):
        self.assertIsNone(factual_draft("Église Saint-Martin","Le château voisin fut construit en 1720."))
        self.assertIsNone(factual_draft("Église Saint-Martin","L'église Saint-Martin a été restaurée en 1720."))
        self.assertIsNone(factual_draft("Église Saint-Martin","L'église Saint-Martin ouvre en 2025."))
if __name__=="__main__":unittest.main()
