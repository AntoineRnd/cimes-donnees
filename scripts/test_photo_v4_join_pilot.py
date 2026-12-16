import unittest
from photo_v4_join_pilot import licence,photo_name,values
class PilotTests(unittest.TestCase):
    def meta(self,url,name="CC BY-SA 3.0 FR",artist="Author",restrictions=""):
        return {k:{"value":v} for k,v in {"LicenseUrl":url,"LicenseShortName":name,"Artist":artist,"Restrictions":restrictions}.items()}
    def test_licenses(self):
        for url in ("https://creativecommons.org/licenses/by-sa/3.0/fr/","https://creativecommons.org/licenses/by/4.0/","https://creativecommons.org/licenses/by/2.0/de/deed.fr"):
            self.assertIsNotNone(licence(self.meta(url)))
        self.assertIsNotNone(licence(self.meta("https://creativecommons.org/publicdomain/zero/1.0/","CC0","")))
        self.assertIsNone(licence(self.meta("https://creativecommons.org/licenses/by-nc/4.0/")))
        self.assertIsNone(licence(self.meta("https://creativecommons.org/licenses/by-sa/4.0/",artist="")))
        self.assertIsNone(licence(self.meta("https://creativecommons.org/licenses/by-sa/4.0/",restrictions="restriction")))
        self.assertIsNone(licence(self.meta("https://creativecommons.org.fake.org/licenses/by/4.0/")))
    def test_file_names(self):
        self.assertEqual(photo_name("File:Chateau_test.jpg"),"Chateau test.jpg")
        self.assertEqual(photo_name("https://commons.wikimedia.org/wiki/File:Chateau%20test.jpg"),"Chateau test.jpg")
        for s in ("Category:Chateau","File:Map.svg","https://other.example/a.jpg","x.jpg|y.jpg"):
            self.assertIsNone(photo_name(s))
    def test_deprecated_claims(self):
        entity={"claims":{"P18":[{"rank":"deprecated","mainsnak":{"datavalue":{"value":"bad.jpg"}}},{"rank":"normal","mainsnak":{"datavalue":{"value":"ok.jpg"}}}]}}
        self.assertEqual(values(entity,"P18"),["ok.jpg"])
if __name__=="__main__":unittest.main()
