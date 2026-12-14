import unittest
from photo_exceptional_pilot import add_file, wiki_files, entity_identity, inspect_file

class ExceptionalPhotoTests(unittest.TestCase):
    def test_primary_photo_first_available(self):
        out={}
        self.assertTrue(wiki_files(out,{"pageprops":{"wikibase_item":"Q1"},"pageimage":"Vue.jpg","images":[{"title":"Fichier:Vue.jpg"},{"title":"Fichier:Autre.jpg"}]},"fr","Q1"))
        self.assertEqual(out["vue.jpg"]["sources"],["frwiki_primary","frwiki_article"])
        self.assertIn("autre.jpg",out)
    def test_homonym_page_rejected(self):
        out={}
        self.assertFalse(wiki_files(out,{"pageprops":{"wikibase_item":"Q2"},"pageimage":"Vue.jpg"},"fr","Q1"))
        self.assertEqual(out,{})
    def test_no_logo(self):
        out={}
        add_file(out,"Logo du château.png","frwiki_primary")
        self.assertFalse(out)
    def test_missing_coordinates_held_for_review(self):
        self.assertEqual(entity_identity({"name":"Château","lat":45,"lon":5},{})["state"],"needs_identity_review")
    def test_rights_missing_never_visual_ready(self):
        c={"file":"Vue.jpg","sources":["frwiki_primary"]}
        p={"title":"File:Vue.jpg","imageinfo":[{"mime":"image/jpeg","width":800,"height":600,"descriptionurl":"https://commons.wikimedia.org/wiki/File:Vue.jpg"}]}
        self.assertEqual(inspect_file(c,p,{"state":"supported"},{})["status"],"rights_review")
if __name__=="__main__":unittest.main()
