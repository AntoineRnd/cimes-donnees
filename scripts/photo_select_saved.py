"""Select reviewable candidates from saved audits, never publish automatically."""
import json,re,pathlib,sys,collections
from photo_identity_v2 import subject_match,near,words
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
        if not c.get("artist") or not c.get("license_url") or min(c.get("width") or 0,c.get("height") or 0)<400:continue
        if not re.fullmatch(r"CC BY(?:-SA)? (?:1\.0|2\.0|2\.5|3\.0|4\.0)|CC0(?: 1\.0)?|Public domain|Domaine public",c.get("lic",""),re.I):continue
        coords=[x for x in c.get("coordinates",[]) if x.get("lat") is not None and x.get("lon") is not None]
        if coords and not near(p,coords,2000):continue
        exact=subject_match(r["name"],c["file"])
        local=near(p,coords,300) or "localized-title" in s
        direct=bool(s & {"wikidata","deep-p18","depicts-p180"})
        category=bool(s & {"subject-category-local","wikidata-category"})
        title=" ".join(words(c["file"]))
        if re.search(r"\b(vue depuis|view from|vu depuis|taken from|prise depuis|panorama depuis|blason|armoiries|logo|carte postale)\b",title):continue
        preferred=c.get("visual_feedback") in ("preferred","accepted")
        if preferred or (exact and (local or direct or category)) or (direct and local and c.get("quality") in ("review","priority_review")):
            eligible.append(c)
    chosen=eligible[0] if eligible else None
    out.append({"id":r["id"],"name":r["name"],"rarity":r["rarity"],"existing":r["existing"],"status":"visual_pending" if chosen else "manual_review","candidate":chosen,"candidate_count":len(eligible)})
pathlib.Path(sys.argv[2]).write_text(json.dumps(out,ensure_ascii=False,indent=2))
print(json.dumps({"total":len(out),"status":dict(collections.Counter(r["status"] for r in out)),"selected_by_rarity":dict(collections.Counter(str(r["rarity"]) for r in out if r["candidate"])),"published":0}))
