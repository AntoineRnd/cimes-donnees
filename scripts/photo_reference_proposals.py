"""Build a reference-only proposal from human-reviewed Commons photos.

Read-only: never edits catalogue files or approves publication. The checked-out
catalogue snapshot must be reconciled with the final CW5 catalogue separately.
"""
import argparse
import collections
import html
import json
import math
import pathlib
import re
import time
import unicodedata
import urllib.parse
import urllib.request

COMMONS="https://commons.wikimedia.org/w/api.php"
WIKIDATA="https://www.wikidata.org/w/api.php"
UA="CimesPhotoAudit/1.2 (contact@novsite.fr)"
GENERIC=set("le la les de du des d l un une au aux parc jardin tour eglise chapelle fontaine lac pont mairie chateau belvedere monument musee site source grotte cascade mine mines fort porte fresque calvaire ville saint sainte st".split())

def norm(s):
    return " ".join(re.sub(r"[^a-z0-9 ]"," ",unicodedata.normalize("NFKD",str(s or "").lower()).encode("ascii","ignore").decode()).split())

def key(s):
    return str(s or "").removeprefix("File:").replace("_"," ").strip().casefold()

def plain(s):
    return html.unescape(re.sub(r"<[^>]*>"," ",str(s or ""))).strip()

def request(url,params):
    for attempt in range(2):
        time.sleep(1 if attempt==0 else 8)
        try:
            req=urllib.request.Request(url+"?"+urllib.parse.urlencode(params),headers={"User-Agent":UA})
            with urllib.request.urlopen(req,timeout=30) as r:
                data=json.load(r)
            if "error" in data:
                raise RuntimeError(str(data["error"])[:250])
            return data
        except (OSError,ValueError,RuntimeError) as e:
            if attempt==1: raise
    raise RuntimeError("unreachable")

def distance_m(a,b,c,d):
    return math.hypot((a-c)*111195,(b-d)*111195*math.cos(math.radians((a+c)/2)))

def rights(md):
    # MediaWiki may return an empty array instead of an extmetadata object.
    # Treat malformed or missing rights metadata as unknown, never approved.
    if not isinstance(md,dict):md={}
    def get(k):
        field=md.get(k,{})
        value=field.get("value","") if isinstance(field,dict) else ""
        return plain(value) if isinstance(value,str) else ""
    lic,artist,url=get("LicenseShortName"),get("Artist"),get("LicenseUrl")
    restriction=get("Restrictions")
    match=re.fullmatch(r"CC BY(-SA)? ([1-4]\.0)",lic,re.I)
    expected=None
    if match:
        expected="/licenses/"+("by-sa" if match[1] else "by")+"/"+match[2]+"/"
    elif lic.casefold()=="cc0":
        expected="/publicdomain/zero/1.0/"
    elif lic.casefold()=="public domain":
        expected="/publicdomain/mark/1.0/"
    u=urllib.parse.urlsplit(url)
    # Creative Commons localized deed and legal-code pages carry the same license.
    license_path=re.sub(r"/(?:deed|legalcode)(?:\.[a-zA-Z0-9_-]+)?/?$","/",u.path)
    valid=bool(expected and u.scheme in ("https","http") and u.hostname in ("creativecommons.org","www.creativecommons.org") and not u.username and not u.password and u.port in (None,80,443) and license_path.rstrip("/") == expected.rstrip("/"))
    return {"license":lic,"license_url":url,"artist":artist,"restrictions":restriction,
            "metadata_pass":bool(valid and artist and not restriction)}

def assess(entry,place,page,p18):
    """User preference + independent metadata evidence; neither alone approves a photo."""
    result={"place_id":str(entry["place_id"]),"place":entry["place"],"file":entry["file"],
            "visual_feedback":entry["visual_feedback"],"status":"hold","reasons":[]}
    def hold(reason):
        result["reasons"].append(reason)
    if entry["visual_feedback"] not in ("preferred","accepted","fallback"):
        hold("not visually accepted")
    if entry.get("identity_assessment") in ("suspected_mismatch","wrong_subject"):
        hold("identity conflict in calibration")
    if not place:
        hold("missing or ambiguous catalogue ID")
        return result
    result.update({"catalogue_name":place.get("n"),"lat":place.get("lat"),"lon":place.get("lon"),"old_img":place.get("img"),"wikidata":place.get("wd")})
    if norm(entry["place"])!=norm(place.get("n")):
        hold("catalogue name differs from reviewed name")
    ii=next(iter(page.get("imageinfo",[])),{})
    metadata=ii.get("extmetadata",{})
    r=rights(metadata)
    result["rights"]=r
    if not r["metadata_pass"]:
        hold("license, attribution or restrictions need review")
    if not ii.get("descriptionurl") or ii.get("mime") not in ("image/jpeg","image/png","image/webp") or min(ii.get("width",0),ii.get("height",0))<150:
        hold("file unavailable or invalid")
    result["source_page"]=ii.get("descriptionurl")
    # Image geotag can locate the camera, not necessarily the depicted subject.
    # Require specific name match and human-reviewed subject in addition to proximity.
    name=norm(place.get("n"))
    title=norm(entry["file"].rsplit(".",1)[0])
    specific=bool(set(name.split())-GENERIC)
    name_match=bool(name and (" "+name+" ") in (" "+title+" "))
    coords=page.get("coordinates",[])
    distances=[]
    for c in coords:
        if c.get("globe","earth")=="earth":
            try: distances.append(distance_m(float(place["lat"]),float(place["lon"]),float(c["lat"]),float(c["lon"])))
            except (ValueError,TypeError,KeyError): pass
    nearest=min(distances,default=None)
    direct=key(entry["file"]) in p18.get(str(place.get("wd")),set())
    local=bool(specific and name_match and nearest is not None and nearest<=200)
    result["identity_evidence"]={"wikidata_P18":direct,"specific_name_match":specific and name_match,"photo_geotag_distance_m":round(nearest) if nearest is not None else None,"local_name_and_geotag":local}
    if not (direct or local):
        hold("independent identity evidence insufficient")
    if nearest is not None and nearest>1000:
        hold("geotag conflicts with catalogue position")
    if not result["reasons"]:
        result["status"]="reference_proposal"
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",default="photo-reference-proposals.json")
    a=parser.parse_args()
    entries=[]
    for path in sorted(pathlib.Path("scripts").glob("photo_calibration_*.json")):
        entries.extend(json.loads(path.read_text(encoding="utf-8"))["entries"])
    ids={str(e["place_id"]) for e in entries}
    places={}
    ambiguous=set()
    for path in sorted(pathlib.Path("data").glob("*/lieux/*.json")):
        if path.name=="index.json": continue
        for p in json.loads(path.read_text(encoding="utf-8")).get("elements",[]):
            i=str(p["id"])
            if i not in ids: continue
            if i in places and any(places[i].get(k)!=p.get(k) for k in ("n","lat","lon","img","wd")): ambiguous.add(i)
            places.setdefault(i,p)
    for i in ambiguous: places.pop(i,None)
    files=sorted({e["file"] for e in entries if e["visual_feedback"] in ("preferred","accepted","fallback") and e.get("identity_assessment") not in ("wrong_subject","suspected_mismatch")})
    pages={}
    for i in range(0,len(files),20):
        data=request(COMMONS,{"action":"query","titles":"|".join("File:"+f for f in files[i:i+20]),"prop":"imageinfo|coordinates","iiprop":"url|size|mime|extmetadata","iiextmetadatafilter":"Artist|LicenseShortName|LicenseUrl|Restrictions","format":"json"})
        for page in data.get("query",{}).get("pages",{}).values(): pages[key(page.get("title"))]=page
    qids=sorted({p["wd"] for p in places.values() if re.fullmatch(r"Q\d+",str(p.get("wd") or ""))})
    p18={}
    for i in range(0,len(qids),20):
        data=request(WIKIDATA,{"action":"wbgetentities","ids":"|".join(qids[i:i+20]),"props":"claims","format":"json"})
        for q,e in data.get("entities",{}).items():
            p18[q]={key(c.get("mainsnak",{}).get("datavalue",{}).get("value")) for c in e.get("claims",{}).get("P18",[]) if c.get("rank")!="deprecated"}
    rows=[assess(e,places.get(str(e["place_id"])),pages.get(key(e["file"]),{}),p18) for e in entries]
    proposals={}
    for row in sorted(rows,key=lambda r:({"preferred":0,"accepted":1,"fallback":2}.get(r["visual_feedback"],3),r["file"])):
        if row["status"]=="reference_proposal" and key(row["old_img"])!=key(row["file"]):
            proposals.setdefault(row["place_id"],row)
    result={"status":"review_only_not_applied","calibration_entries":len(entries),"matched_place_ids":len(places),"reference_proposals":list(proposals.values()),"new_reference_proposals":sum(not r["old_img"] for r in proposals.values()),"replacement_proposals":sum(bool(r["old_img"]) for r in proposals.values()),"publication_approved":0,"review_rows":rows,"holds":dict(collections.Counter(reason for r in rows for reason in r["reasons"])),"limitations":["Metadata license check is not independent legal clearance; verify image rights and any third-party rights before publication.","Final CW5 ID, coordinates and current reference must match before integration.","No image bytes in the proposal."]}
    pathlib.Path(a.output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print({k:v for k,v in result.items() if k not in ("review_rows","reference_proposals")},flush=True)
    print("Reference proposals:",len(proposals),flush=True)

if __name__=="__main__":
    main()
