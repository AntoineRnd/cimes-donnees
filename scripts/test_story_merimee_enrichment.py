import unittest,io,csv
from story_merimee_enrichment import distinct,fields,parse_point,period,match,norm,detect_schema
class MerimeeTests(unittest.TestCase):
    def setUp(self):
        self.p={"n":"Église Saint-Martin","c":"eglise","lat":45.0,"lon":4.0}
        self.r={"ref":"PA00123456","title":"Eglise Saint-Martin","other":"","deno":"église","coords":"45.0001, 4","history":"x"*100,"century":"XVIIe siècle","updated":"2026-12-10","commune":"Test"}
    def test_strict_identity_and_draft(self):
        m,_=match({"n1":self.p},{"n1"},[self.r])
        self.assertEqual(len(m),1)
        self.assertEqual(m["n1"]["construction_century"],"XVIIe siècle")
        self.assertNotIn("history",m["n1"])
        self.assertTrue(m["n1"]["source_url"].endswith("PA00123456"))
    def test_no_mismatch_or_ambiguity(self):
        for r in ({**self.r,"coords":"46,4"},{**self.r,"deno":"château"},{**self.r,"title":"Église","other":""}):
            self.assertFalse(match({"n1":self.p},{"n1"},[r])[0])
        self.assertFalse(match({"n1":self.p,"n2":dict(self.p)},{"n1"},[self.r])[0])
        self.assertFalse(match({"n1":self.p},{"n1"},[self.r,{**self.r,"ref":"PA00123457"}])[0])
    def test_apostrophes_and_official_underscore_headers(self):
        self.assertEqual(norm("Dénomination de l’édifice"),norm("Denomination_de_l_edifice"))
        self.assertEqual(norm("Château d’Œuilly"),norm("Chateau d'Oeuilly"))
        m=fields(["Reference","Titre_editorial_de_la_notice","Denomination_de_l_edifice","coordonnees_au_format_WGS84","Historique","Siecle_de_la_campagne_principale_de_construction"])
        self.assertEqual(m["deno"],"Denomination_de_l_edifice")
    def test_delimiter_detected_from_header_not_long_multiline_prose(self):
        headers=["Reference","Titre éditorial de la notice","Dénomination de l’édifice","Coordonnées au format WGS84","Historique","Siècle de la campagne principale de construction"]
        for sep in (";",",","\t"):
            f=io.StringIO()
            w=csv.writer(f,delimiter=sep)
            w.writerow(headers)
            w.writerow(["PA00123456","Église Saint-Martin","église","45,4",("Un texte; avec virgules, et\n des retours à la ligne. "*2000),"XVIIe siècle"])
            f.seek(0)
            delimiter,mapping=detect_schema(f)
            self.assertEqual(delimiter,sep)
            self.assertEqual(mapping["history"],"Historique")
            self.assertEqual(f.tell(),0)
        with self.assertRaises(ValueError):
            detect_schema(io.StringIO("invalid;header\n"))
    def test_schema_and_period(self):
        m=fields(["Reference","Titre éditorial de la notice","Dénomination de l’édifice","Coordonnées au format WGS84","Historique","Siècle de la campagne principale de construction"])
        self.assertEqual(m["ref"],"Reference")
        self.assertEqual(period("17e siècle"),"XVIIe siècle")
        self.assertIsNone(period("XVIIe siècle ; XVIIIe siècle"))
        self.assertIsNone(parse_point("0,0"))
if __name__=="__main__":unittest.main()
