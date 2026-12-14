import unittest
from photo_reference_proposals import assess, rights

def field(v): return {"value":v}
def example():
    e={"place_id":"x1","place":"Tour Exemple","file":"Tour Exemple.jpg","visual_feedback":"preferred"}
    p={"id":"x1","n":"Tour Exemple","lat":45.0,"lon":5.0,"wd":"Q123","img":None}
    md={"Artist":field("Auteur"),"LicenseShortName":field("CC BY-SA 4.0"),"LicenseUrl":field("https://creativecommons.org/licenses/by-sa/4.0/")}
    page={"coordinates":[{"lat":45.0,"lon":5.0001}],"imageinfo":[{"mime":"image/jpeg","width":1200,"height":800,"descriptionurl":"https://commons.wikimedia.org/wiki/File:Tour_Exemple.jpg","extmetadata":md}]}
    return e,p,page

class ReferenceTests(unittest.TestCase):
    def test_local_specific_name(self):
        e,p,page=example()
        self.assertEqual(assess(e,p,page,{})["status"],"reference_proposal")
    def test_conflict_blocks_preferred(self):
        e,p,page=example()
        e["identity_assessment"]="suspected_mismatch"
        self.assertEqual(assess(e,p,page,{"Q123":{"tour exemple.jpg"}})["status"],"hold")
    def test_proximity_alone_is_insufficient(self):
        e,p,page=example()
        e["file"]="Paysage.jpg"
        self.assertEqual(assess(e,p,page,{})["status"],"hold")
    def test_name_alone_is_insufficient(self):
        e,p,page=example()
        page["coordinates"]=[]
        self.assertEqual(assess(e,p,page,{})["status"],"hold")
        self.assertEqual(assess(e,p,page,{"Q123":{"tour exemple.jpg"}})["status"],"reference_proposal")
    def test_geotag_conflict_blocks_direct(self):
        e,p,page=example()
        page["coordinates"]=[{"lat":49,"lon":2}]
        self.assertEqual(assess(e,p,page,{"Q123":{"tour exemple.jpg"}})["status"],"hold")
    def test_restrictions(self):
        e,p,page=example()
        page["imageinfo"][0]["extmetadata"]["Restrictions"]=field("third party rights")
        self.assertEqual(assess(e,p,page,{})["status"],"hold")
    def test_license_link_must_match(self):
        e,p,page=example()
        page["imageinfo"][0]["extmetadata"]["LicenseUrl"]=field("https://creativecommons.org/licenses/by-nc/4.0/")
        self.assertEqual(assess(e,p,page,{})["status"],"hold")
    def test_localized_cc0_deed(self):
        e,p,page=example()
        md=page["imageinfo"][0]["extmetadata"]
        md["LicenseShortName"]=field("CC0")
        md["LicenseUrl"]=field("http://creativecommons.org/publicdomain/zero/1.0/deed.en")
        self.assertEqual(assess(e,p,page,{})["status"],"reference_proposal")
    def test_localized_wrong_license_still_blocked(self):
        e,p,page=example()
        page["imageinfo"][0]["extmetadata"]["LicenseUrl"]=field("https://creativecommons.org/licenses/by-nc/4.0/deed.fr")
        self.assertEqual(assess(e,p,page,{})["status"],"hold")
    def test_changed_catalogue_name(self):
        e,p,page=example()
        p["n"]="Autre Tour"
        self.assertEqual(assess(e,p,page,{})["status"],"hold")
    def test_generic_name_is_insufficient(self):
        e,p,page=example()
        e["place"]=p["n"]="Fresque"
        e["file"]="Fresque.jpg"
        self.assertEqual(assess(e,p,page,{})["status"],"hold")
    def test_rejected_visual(self):
        e,p,page=example()
        e["visual_feedback"]="rejected"
        self.assertEqual(assess(e,p,page,{})["status"],"hold")
if __name__=="__main__":
    unittest.main()
