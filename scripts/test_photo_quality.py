import unittest
from unittest.mock import patch
from PIL import Image, ImageDraw, ImageFilter
from photo_quality import assess, run, download

def sample():
    im=Image.new("L",(320,240),100)
    d=ImageDraw.Draw(im)
    for x in range(10,300,20):
        d.rectangle((x,25,x+9,210),fill=180)
    return im

class QualityTests(unittest.TestCase):
    def test_blur(self):
        im=sample()
        sharp=assess(im,1600,1200)
        blurred=assess(im.filter(ImageFilter.GaussianBlur(6)),1600,1200)
        self.assertGreater(sharp["detail_proxy_10"],blurred["detail_proxy_10"])
    def test_resolution(self):
        im=sample()
        self.assertGreater(assess(im,1600,1200)["resolution_15"],assess(im,300,300)["resolution_15"])
    def test_dark(self):
        self.assertLess(assess(Image.new("L",(320,240),0),1600,1200)["exposure_proxy_12"],assess(sample(),1600,1200)["exposure_proxy_12"])
    def test_crop(self):
        self.assertAlmostEqual(assess(sample(),1600,1200)["center_crop_area_fraction"],1)
        self.assertLess(assess(sample(),4000,1000)["center_crop_area_fraction"],0.5)
    def test_no_automatic_approval(self):
        c={"quality":"priority_review","thumb":"test","width":1600,"height":1200,"review_required":True}
        with patch("photo_quality.download",return_value=sample()):
            r=run({"results":[{"candidates":[c]}]},1,4/3)
        self.assertTrue(c["review_required"])
        self.assertEqual(r["technical_audit"]["automatically_approved"],0)
    def test_proximity_rejected_and_limit(self):
        weak={"quality":"weak","thumb":"not-used","width":1600,"height":1200}
        good={"quality":"review","thumb":"not-used-either","width":1600,"height":1200}
        with patch("photo_quality.download") as mocked:
            r=run({"results":[{"candidates":[weak,good]}]},0,4/3)
            mocked.assert_not_called()
        self.assertEqual(r["technical_audit"]["candidate_instances_scored"],0)
    def test_identity_hold_overrides_visual_preference(self):
        wrong={"quality":"weak","identity_hold":True,"visual_feedback":"preferred","thumb":"wrong","width":1600,"height":1200}
        good={"quality":"review","thumb":"good","width":1600,"height":1200}
        report={"results":[{"candidates":[wrong,good]}]}
        with patch("photo_quality.download",return_value=sample()) as mocked:
            run(report,2,4/3)
            mocked.assert_called_once_with("good")
        self.assertIs(report["results"][0]["candidates"][0],good)
        self.assertNotIn("technical_metrics",wrong)
    def test_external_host_rejected(self):
        with self.assertRaises(ValueError):
            download("https://example.org/photo.jpg")

if __name__=="__main__":
    unittest.main()
