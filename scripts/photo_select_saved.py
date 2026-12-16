"""Conservative selection from saved review queue; no network or publication."""
import json,re,pathlib,sys,collections
from photo_identity_v2 import subject_match,near
from photo_deep_v3 import visual_penalty
rows=json.loads(pathlib.Path(sys.argv[1]).read_text())
out=[]
for r in rows:
    p={"n":r["name"],"lat":r["lat"],"lon":r["lon"]}
    eligible=[]
    for c in r["candidates"]:
        s=set(c.get("sources",[]))
        if c.get("identity_hold") or visual_penalty(p,c["file"]):continue
        if c.get("visual_feedback")=="rejected" or c.get("restrictions"):continue
        if not c.get("artist") or not c.get("license_url") or min(c.get("width") or 0,c.get("height") or 0)<600:continue
        if not subject_match(r["name"],c["file"]):continue
        local=near(p,c.get("coordinates"),200) or "localized-title" in s
        independent=bool(s & {"wikidata","deep-p18","depicts-p180","subject-category-local","wikidata-category"})
        if c.get("quality")=="priority_review" and local and independent:eligible.append(c)
    chosen=eligible[0] if eligible else None
    out.append({"id":r["id"],"name":r["name"],"rarity":r["rarity"],"existing":r["existing"],"status":"strong_metadata_visual_pending" if chosen else "manual_review","candidate":chosen,"candidate_count":len(eligible)})
pathlib.Path(sys.argv[2]).write_text(json.dumps(out,ensure_ascii=False,indent=2))
print(json.dumps({"total":len(out),"status":dict(collections.Counter(r["status"] for r in out)),"strong_by_rarity":dict(collections.Counter(str(r["rarity"]) for r in out if r["candidate"])),"published":0}))
