"""Read-only technical ranking of photo_audit.py candidates; never approves images."""
import argparse
import collections
import io
import json
import pathlib
import statistics
import time
import urllib.parse
import urllib.request
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 20_000_000
MAX_BYTES = 4_000_000
UA = "CimesPhotoAudit/1.1 (contact@novsite.fr)"

def clamp(x):
    return max(0.0, min(1.0, x))

def assess(image, width, height, card_ratio=4/3):
    """Technical proxies only: no subject recognition or aesthetic assessment."""
    image = ImageOps.exif_transpose(image).convert("L")
    image.thumbnail((320, 320))
    w, h = image.size
    if min(w, h) < 16:
        raise ValueError("thumbnail too small")
    px = list(image.getdata())
    n = len(px)
    dark = sum(v <= 12 for v in px) / n
    bright = sum(v >= 243 for v in px) / n
    mean = statistics.mean(px)
    contrast = statistics.pstdev(px)
    lap = [4*px[y*w+x]-px[y*w+x-1]-px[y*w+x+1]-px[(y-1)*w+x]-px[(y+1)*w+x]
           for y in range(1,h-1) for x in range(1,w-1)]
    sharp = statistics.pvariance(lap)
    resolution = 15 * clamp(min(width, height) / 1000)
    detail = 10 * clamp(sharp / 300)
    exposure = 12 * clamp(1-(dark+bright)) * clamp(1-abs(mean-127.5)/127.5)
    tonal_range = 8 * clamp(contrast/45)
    ratio = width/height
    crop_retained = min(ratio/card_ratio, card_ratio/ratio)
    return {
        "technical_score_45": round(resolution+detail+exposure+tonal_range,2),
        "resolution_15": round(resolution,2), "detail_proxy_10": round(detail,2),
        "exposure_proxy_12": round(exposure,2), "contrast_proxy_8": round(tonal_range,2),
        "center_crop_area_fraction": round(crop_retained,3),
        "dark_fraction": round(dark,3), "bright_fraction": round(bright,3),
        "sharpness_proxy": round(sharp,2), "mean_luminance": round(mean,2),
        "manual_review_required": True,
    }

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def download(url):
    u=urllib.parse.urlsplit(url)
    if u.scheme != "https" or u.hostname not in ("upload.wikimedia.org", "thumb.wikimedia.org") or u.username or u.password or u.port not in (None,443):
        raise ValueError("unapproved thumbnail host")
    time.sleep(0.5)
    opener=urllib.request.build_opener(NoRedirect())
    with opener.open(urllib.request.Request(url, headers={"User-Agent":UA}), timeout=20) as r:
        raw=r.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:
        raise ValueError("thumbnail exceeds byte limit")
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in ("JPEG","PNG","WEBP"):
            raise ValueError("unsupported format")
        im.load()
        return im.copy()

def run(report, limit, card_ratio):
    seen={}
    errors=collections.Counter()
    scored=0
    attempted=0
    for row in report.get("results",[]):
        for c in row.get("candidates",[]):
            if c.get("identity_hold") or c.get("quality")=="reject" or (c.get("quality") not in ("priority_review","review") and c.get("visual_feedback") not in ("preferred","accepted")) or not c.get("thumb"):
                continue
            key=c["thumb"]
            if key not in seen:
                if attempted>=limit:
                    continue
                attempted+=1
                try:
                    width,height=int(c["width"]),int(c["height"])
                    if min(width,height)<=0:
                        raise ValueError("invalid source size")
                    seen[key]=assess(download(key),width,height,card_ratio)
                except Exception as e:
                    errors[type(e).__name__ + ": " + str(e)[:160]]+=1
                    seen[key]=None
            if seen[key] is not None:
                c["technical_metrics"]=seen[key].copy()
                scored+=1
            c["review_required"]=True
        # Evidence of identity always comes before visual ranking.
        priority={"priority_review":0,"review":1,"weak":2,"reject":3}
        row["candidates"].sort(key=lambda c:(4 if c.get("quality")=="reject" else 3 if c.get("identity_hold") else {"preferred":0,"accepted":1}.get(c.get("visual_feedback"),2), priority.get(c.get("quality"),4),
            -c.get("technical_metrics",{}).get("technical_score_45",-1)))
    report["technical_audit"]={"unique_thumbnails_attempted":attempted,
        "candidate_instances_scored":scored,"errors":dict(errors),
        "card_ratio_assumption":card_ratio,"automatically_approved":0,
        "limitations":"Thumbnail proxies only. Subject, composition, license, color, watermarks and crop safety require review."}
    return report

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",default="photo-audit.json")
    p.add_argument("--output",default="photo-ranked.json")
    p.add_argument("--limit",type=int,default=80)
    p.add_argument("--card-ratio",type=float,default=4/3)
    a=p.parse_args()
    if not 0<=a.limit<=500 or not 0.1<=a.card_ratio<=10:
        p.error("invalid limit or card ratio")
    report=run(json.loads(pathlib.Path(a.input).read_text()),a.limit,a.card_ratio)
    pathlib.Path(a.output).write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(report["technical_audit"])

if __name__=="__main__":
    main()
