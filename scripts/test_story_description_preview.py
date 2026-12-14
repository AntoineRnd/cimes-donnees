import unittest
from story_description_preview import excerpt
class DescriptionPreviewTests(unittest.TestCase):
    def test_short_complete_notice(self):
        s="Cet édifice du XVIIe siècle possède un clocher et une façade en pierre."
        self.assertEqual(excerpt(s,True)["text"],s)
    def test_exclude_practical_info(self):
        s="Ce château historique conserve une façade Renaissance et deux tours. Réservations au guichet."
        self.assertNotIn("Réservations",excerpt(s,True)["text"])
        self.assertTrue(excerpt(s,True)["excerpt"])
    def test_do_not_call_generic_history(self):
        self.assertIsNone(excerpt("Ce lieu présente des collections de peinture et des objets de décoration.",True))
    def test_no_sentence_fragment(self):
        self.assertIsNone(excerpt("Cet édifice historique "+("très ancien "*100)+".",True))
if __name__=="__main__":unittest.main()
