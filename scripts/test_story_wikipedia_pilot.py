import unittest
from story_wikipedia_pilot import inspect,panel
class WikiPilotTests(unittest.TestCase):
    def setUp(self):
        self.p={"id":"n1","name":"Église Saint-Martin","rarity":"remarquable","category":"eglise","lat":45.0,"lon":4.0}
        self.page={"ns":0,"title":"Église Saint-Martin (Test)","pageprops":{"wikibase_item":"Q42"},"coordinates":[{"lat":45.0001,"lon":4.0,"primary":"","globe":"earth"}],"fullurl":"https://fr.wikipedia.org/wiki/Test","pageid":123,"lastrevid":456}
    def test_candidate(self):
        self.assertEqual(inspect(self.p,[self.page],{})["qid"],"Q42")
    def test_reject_ambiguity_and_ownership(self):
        self.assertIsNone(inspect(self.p,[self.page],{"Q42":{"n2"}}))
        self.assertIsNone(inspect(self.p,[self.page,self.page],{}))
        self.assertIsNone(inspect(self.p,[{**self.page,"title":"Chapelle Saint-Martin"}],{}))
        self.assertIsNone(inspect(self.p,[{**self.page,"pageprops":{"wikibase_item":"Q42","disambiguation":""}}],{}))
        self.assertIsNone(inspect(self.p,[{**self.page,"coordinates":[{"lat":46,"lon":4,"primary":""}]}],{}))
    def test_panel_excludes_prior_leads_and_generic_names(self):
        self.assertEqual(panel([self.p],{"n1"}),[])
        self.assertEqual(panel([{**self.p,"name":"Église"}],set()),[])
        self.assertEqual(len(panel([self.p],set())),1)
if __name__=="__main__":unittest.main()
