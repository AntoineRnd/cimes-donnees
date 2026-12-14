import unittest,collections
from photo_priority_audit import digest
from story_coverage_audit import clean_text,classify,frozen,story_scope
class StoryCoverageTests(unittest.TestCase):
    def test_scope_keeps_nature_optional(self):
        for p in ({"c":"sommet"},{"c":"lac"},{"c":"col"}):
            self.assertEqual(story_scope(p),"nature_facultative")
        for p in ({"c":"eglise"},{"c":"fort"},{"c":"site","t2":"chateau"}):
            self.assertEqual(story_scope(p),"patrimoine_materiel")
        for p in ({"c":"grotte","f":"nature"},{"c":"site"},{"c":"parc"}):
            self.assertEqual(story_scope(p),"mixte_a_examiner")
    def test_description_is_not_source_approval(self):
        r=classify({"desc":"<p>Un lieu &amp; son histoire.</p>","wd":"Q42"},["n1"],set(),{"Q42":["frwiki","cebwiki"]},False)
        self.assertTrue(r["description_present"])
        self.assertFalse(r["description_120_chars"])
        self.assertTrue(r["frwiki_verified_snapshot"])
        self.assertFalse(r["other_wikipedia_snapshot"])
        self.assertNotIn("approved",r)
    def test_rejected_identity_not_used_for_wikipedia(self):
        r=classify({"wd":"Q42"},["n1","n2"],{"n2"},{"Q42":["frwiki"]},True)
        self.assertIsNone(r["qid"])
        self.assertFalse(r["frwiki_verified_snapshot"])
        self.assertEqual(r["datatourisme_index_ids"],["n2"])
    def test_empty_and_bot_only(self):
        r=classify({"desc":" <p> </p>","wd":"Q1"},["n1"],set(),{"Q1":["cebwiki","warwiki"]},False)
        self.assertFalse(r["description_present"])
        self.assertFalse(r["other_wikipedia_snapshot"])
    def test_frozen_map_and_reject_wrong_input(self):
        base={str(i):"exceptionnelle" for i in range(10)}
        holds=list(base)[:8]
        result={i:("remarquable" if i in holds else v) for i,v in base.items()}
        contract={"source":{"canonical_json_sha256":digest(base)},"manual_holds":holds,"manual_holds_expected_before":"exceptionnelle","manual_holds_after":"remarquable","frozen_registry_sha256":digest(result),"counts":dict(collections.Counter(result.values()))}
        self.assertEqual(frozen(contract,base,[{"id":i} for i in holds]),result)
        self.assertEqual(base["0"],"exceptionnelle")
        with self.assertRaises(ValueError):frozen(contract,base,[{"id":"wrong"}])
if __name__=="__main__":unittest.main()
