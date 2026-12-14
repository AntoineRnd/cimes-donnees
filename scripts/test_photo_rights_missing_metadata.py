"""Regression: a missing rights object cannot abort reference discovery."""
import unittest
from photo_reference_proposals import rights

class MissingRightsMetadataTest(unittest.TestCase):
    def test_empty_list(self):
        r=rights([])
        self.assertFalse(r["metadata_pass"])
        self.assertEqual(r["license"],"")
    def test_null(self):
        self.assertFalse(rights(None)["metadata_pass"])
    def test_malformed_fields(self):
        self.assertFalse(rights({"LicenseShortName":[],"Artist":None,"LicenseUrl":{"value":[]}})["metadata_pass"])
    def test_valid_license(self):
        self.assertTrue(rights({"LicenseShortName":{"value":"CC BY 4.0"},"Artist":{"value":"Author"},"LicenseUrl":{"value":"https://creativecommons.org/licenses/by/4.0/"}})["metadata_pass"])

if __name__=="__main__":unittest.main()
