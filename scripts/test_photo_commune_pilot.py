import unittest
from photo_commune_pilot import candidates,file_key,verified,panel,municipalities
class CommunePhotoPilotTests(unittest.TestCase):
    def row(self,item="Q1",code="01001",name="A.jpg"):
        return {"code":{"value":code},"item":{"value":"http://www.wikidata.org/entity/"+item},"image":{"value":"http://commons.wikimedia.org/wiki/Special:FilePath/"+name}}
    def test_existing_method(self):
        self.assertEqual(candidates("01001",[self.row(name="B.jpg"),self.row(name="A.jpg")]),("p18_candidate",["A.jpg","B.jpg"]))
        self.assertEqual(candidates("01001",[self.row(),self.row(item="Q2")]),("ambiguous_identity",[]))
        self.assertEqual(candidates("01001",[self.row(code="01002")]),("no_p18",[]))
        self.assertIsNone(file_key("https://example.com/wiki/Special:FilePath/A.jpg"))
    def test_rights_gate(self):
        info={"extmetadata":{"LicenseShortName":{"value":"CC BY-SA 4.0"},"Artist":{"value":"<b>Author</b>"}},"mime":"image/jpeg","width":900,"height":600,"descriptionurl":"https://commons.wikimedia.org/wiki/File:A.jpg"}
        self.assertEqual(verified(info)["author"],"Author")
        self.assertIsNone(verified({**info,"height":100}))
        self.assertIsNone(verified({**info,"mime":"image/svg+xml"}))
        self.assertIsNone(verified({**info,"extmetadata":{"LicenseShortName":{"value":"All rights reserved"},"Artist":{"value":"Author"}}}))
    def test_official_codes(self):
        x=municipalities([{"code":"01001","nom":"Commune A","population":200},{"code":"2A001","nom":"Commune B","population":800},{"code":"97101","nom":"Commune C","population":1200}])
        self.assertEqual(set(x),{"01001","2A001"})
        self.assertEqual(len(panel(x)[0]),2)
        with self.assertRaises(ValueError):
            municipalities([{"code":"01001","nom":"A","population":1},{"code":"01001","nom":"B","population":2}])
if __name__=="__main__":unittest.main()
