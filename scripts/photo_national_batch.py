"""National high-confidence photo reference proposals using batched Wikimedia APIs.
Read-only catalogue; no image downloads, paid services or publication.
"""
import argparse
import collections
import json
import pathlib
import re
import time
from photo_reference_proposals import request, rights, key, norm, distance_m, COMMONS, WIKIDATA
from photo_title_search import title_query

def batches(items,size):
    for i in range(0,len(items),size): yield items[i:i+size]

def claims(entity,prop):
    return [c.get("mainsnak",{}).get("datavalue",{}).get("value") for c in entity.get("claims",{}).get(prop,[]) if c.get("rank")!="deprecated"]

def candidates(entity, wiki_image=None):
    files={}
    for file in claims(entity,"P18"):
        if isinstance(file,str) and re.search(r"\.(jpe?g|png|webp)$",file,re.I):
            files.setdefault(key(file),{"file":file,"source":"wikidata_P18"})
    if isinstance(wiki_image,str) and re.search(r"\.(jpe?g|png|webp)$",wiki_image,re.I):
        files.setdefault(key(wiki_image),{"file":wiki_image,"source":"frwiki_pageimage"})
    return list(files.values())

def identity(place,entity):
    # A linked QID is evidence but not infallible. Require a nearby Earth coordinate
    # and a name supported by a French label/alias or linked French article.
    if not title_query(place.get("n")): return False
    names=[entity.get("labels",{}).get("fr",{}).get("value",""),
           entity.get("sitelinks",{}).get("frwiki",{}).get("title","")]
    names.extend(a.get("value","") for a in entity.get("aliases",{}).get("fr",[]))
    n=norm(place.get("n"))
    if not n or not any(norm(x)==n or norm(re.sub(r"\s*\([^)]*\)$","",x))==n for x in names if x): return False
    ds=[]
    for c in claims(entity,"P625"):
        if not isinstance(c,dict) or not str(c.get("globe","")).endswith("/Q2"): continue
        try: ds.append(distance_m(float(place["lat"]),float(place["lon"]),float(c["latitude"]),float(c["longitude"])))
        except (ValueError,TypeError,KeyError): continue
    return bool(ds and min(ds)<=1000)

def assess(place,entity,c,page,feedback):
    if not identity(place,entity): return None
    if feedback.get("visual_feedback")=="rejected" or feedback.get("identity_assessment") in ("suspected_mismatch","wrong_subject"): return None
    ii=next(iter(page.get("imageinfo",[])),{})
    r=rights(ii.get("extmetadata",{}))
    if not r["metadata_pass"] or ii.get("mime") not in ("image/jpeg","image/png","image/webp") or min(ii.get("width",0),ii.get("height",0))<150: return None
    if not ii.get("descriptionurl"): return None
    title=norm(c["file"])
    if re.search(r"\b(logo|blason|flag|drapeau|carte|map|plan cadastral|coat of arms|portrait|sticker|autocollant)\b",title): return None
    return {"id":str(place["id"]),"name":place["n"],"qid":place["wd"],"lat":place["lat"],"lon":place["lon"],
            "file":page.get("title","File:"+c["file"]).removeprefix("File:"),"source":c["source"],
            "page":ii["descriptionurl"],"artist":r["artist"],"license":r["license"],"license_url":r["license_url"],
            "status":"technical_proposal_visual_review_pending"}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--max-qids",type=int,default=3000)
    parser.add_argument("--offset",type=int,default=0)
    parser.add_argument("--output",default="photo-national-batch")
    a=parser.parse_args()
    if not 1<=a.max_qids<=10000 or a.offset<0: parser.error("invalid batch bounds")
    out=pathlib.Path(a.output);out.mkdir(exist_ok=True,parents=True)
    byid={};regions={};conflicts=set()
    for folder in sorted(pathlib.Path("data").glob("*/lieux")):
        local={}
        for path in sorted(folder.glob("*.json")):
            if path.name=="index.json":continue
            for p in json.loads(path.read_text(encoding="utf-8")).get("elements",[]):
                i=str(p["id"]);local.setdefault(i,p)
                if i in byid and any(byid[i].get(k)!=p.get(k) for k in ("n","wd","lat","lon","img")): conflicts.add(i)
                byid.setdefault(i,p)
        regions[folder.parent.name]=local
    grouped=collections.defaultdict(list)
    for i,p in byid.items():
        if i not in conflicts and not p.get("img") and re.fullmatch(r"Q\d+",str(p.get("wd") or "")): grouped[p["wd"]].append(p)
    feedback={}
    for path in pathlib.Path("scripts").glob("photo_calibration_*.json"):
        for e in json.loads(path.read_text(encoding="utf-8"))["entries"]: feedback[(str(e["place_id"]),key(e["file"]))]=e
    qids=sorted(grouped,key=lambda q:int(q[1:]))
    selected=qids[a.offset:a.offset+a.max_qids]
    proposals={};holds=collections.Counter();processed=0;failures=[]
    report={"unique_catalogue_places":len(byid),"unique_existing_refs":sum(bool(p.get("img")) for p in byid.values()),"conflicting_ids":len(conflicts),
            "regional_places":sum(len(r) for r in regions.values()),"regional_existing_refs":sum(bool(p.get("img")) for r in regions.values() for p in r.values()),
            "missing_with_qid":sum(len(v) for v in grouped.values()),"eligible_qids":len(qids),"selected_qids":len(selected),"offset":a.offset,"publication_approved":0}
    def save():
        (out/"proposals.json").write_text(json.dumps(list(proposals.values()),ensure_ascii=False),encoding="utf-8")
        (out/"summary.json").write_text(json.dumps({**report,"processed_qids":processed,"next_offset":a.offset+processed if not failures else None,
            "technical_proposals":len(proposals),"holds":dict(holds),"failed_batches":failures},ensure_ascii=False,indent=2),encoding="utf-8")
    save()
    for chunk in batches(selected,40):
        try:
            entities=request(WIKIDATA,{"action":"wbgetentities","ids":"|".join(chunk),"props":"claims|labels|aliases|sitelinks","languages":"fr","sitefilter":"frwiki","format":"json"}).get("entities",{})
            eligible={q:e for q,e in entities.items() if q in grouped and any(identity(p,e) for p in grouped[q])}
            titles={q:e.get("sitelinks",{}).get("frwiki",{}).get("title") for q,e in eligible.items() if not candidates(e)}
            titles={q:t for q,t in titles.items() if t}
            wiki={}
            if titles:
                data=request("https://fr.wikipedia.org/w/api.php",{"action":"query","titles":"|".join(titles.values()),"prop":"pageimages","piprop":"name","pilicense":"free","format":"json"})
                wiki={p.get("title"):p.get("pageimage") for p in data.get("query",{}).get("pages",{}).values()}
            files={};byq={}
            for q,e in eligible.items():
                cs=candidates(e,wiki.get(titles.get(q)))[:3];byq[q]=cs
                for c in cs:files[key(c["file"])]=c["file"]
            pages={}
            for fs in batches(list(files.values()),25):
                d=request(COMMONS,{"action":"query","titles":"|".join("File:"+f for f in fs),"prop":"imageinfo","iiprop":"url|size|mime|extmetadata","iiextmetadatafilter":"Artist|LicenseShortName|LicenseUrl|Restrictions","format":"json"})
                for p in d.get("query",{}).get("pages",{}).values():pages[key(p.get("title"))]=p
            for q in chunk:
                for p in grouped[q]:
                    if q not in eligible or not identity(p,eligible[q]):
                        holds["identity_not_confirmed"]+=1;continue
                    for c in byq.get(q,[]):
                        result=assess(p,eligible[q],c,pages.get(key(c["file"]),{}),feedback.get((str(p["id"]),key(c["file"])),{}))
                        if result:
                            proposals[str(p["id"])]=result;break
                    else:holds["no_eligible_image_metadata"]+=1
            processed+=len(chunk)
        except (OSError,ValueError,RuntimeError,KeyError) as e:
            failures.append({"qids":chunk,"error":str(e)[:200]})
            save();break
        save()
        if processed%200==0:print("Processed QIDs:",processed,"proposals:",len(proposals),flush=True)
    print(json.loads((out/"summary.json").read_text()),flush=True)
    if failures:raise SystemExit(2)
if __name__=="__main__":main()
