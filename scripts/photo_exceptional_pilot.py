"""Find reference candidates for exceptional cards using the qualified audit.
No catalogue or rarity edits. No photos downloaded. No automatic publication.
"""
import argparse
import collections
import html
import json
import pathlib
import re
from photo_reference_proposals import request, rights, key, norm, distance_m, COMMONS, WIKIDATA
from photo_national_batch import batches, claims

RASTER=re.compile(r"\.(?:jpe?g|png|webp)$",re.I)
NONPHOTO=re.compile(r"\b(?:logo|blason|flag|drapeau|carte|map|plan cadastral|coat of arms|portrait|sticker|autocollant|icon|icone|pictogramme)\b")
SOURCE_ORDER={"frwiki_primary":0,"wikidata_P18":1,"enwiki_primary":2,"frwiki_article":3,"enwiki_article":4,"commons_category":5}

def add_file(out,file,source):
    if not isinstance(file,str):return
    file=file.removeprefix("File:").removeprefix("Fichier:")
    if not RASTER.search(file) or NONPHOTO.search(norm(file)):return
    row=out.setdefault(key(file),{"file":file,"sources":[]})
    if source not in row["sources"]:row["sources"].append(source)

def wiki_files(out,page,lang,expected_qid):
    # Check that the actual article belongs to the expected entity, not a homonym.
    if page.get("pageprops",{}).get("wikibase_item")!=expected_qid:return False
    add_file(out,page.get("pageimage"),lang+"wiki_primary")
    for image in page.get("images",[])[:25]:
        add_file(out,image.get("title"),lang+"wiki_article")
    return True

def entity_identity(place,entity):
    # Separate contradictory coordinates from missing evidence; keep the latter
    # for manual review instead of discarding correctly linked pages.
    ds=[]
    for c in claims(entity,"P625"):
        if isinstance(c,dict) and str(c.get("globe","")).endswith("/Q2"):
            try:ds.append(distance_m(float(place["lat"]),float(place["lon"]),float(c["latitude"]),float(c["longitude"])))
            except (TypeError,KeyError,ValueError):pass
    names=[entity.get("labels",{}).get("fr",{}).get("value","")]
    names.extend(a.get("value","") for a in entity.get("aliases",{}).get("fr",[]))
    names.append(entity.get("sitelinks",{}).get("frwiki",{}).get("title",""))
    n=norm(place.get("name"))
    exact=bool(n and any(n==norm(x) or n==norm(re.sub(r"\s*\([^)]*\)$","",x)) for x in names if x))
    nearest=min(ds,default=None)
    return {"name_match":exact,"distance_m":round(nearest) if nearest is not None else None,
            "state":"conflict" if nearest is not None and nearest>2000 else "supported" if exact and nearest is not None and nearest<=1000 else "needs_identity_review"}

def inspect_file(candidate,page,identity,feedback):
    if feedback.get("visual_feedback")=="rejected" or feedback.get("identity_assessment") in ("suspected_mismatch","wrong_subject"):return None
    ii=next(iter(page.get("imageinfo",[])),{})
    r=rights(ii.get("extmetadata",{}))
    if ii.get("mime") not in ("image/jpeg","image/png","image/webp") or min(ii.get("width",0),ii.get("height",0))<150 or not ii.get("descriptionurl"):return None
    # Keep incomplete license metadata visible for diagnosis, never as publishable.
    sources=sorted(candidate["sources"],key=SOURCE_ORDER.get)
    return {"file":page.get("title","File:"+candidate["file"]).removeprefix("File:"),"sources":sources,
            "page":ii["descriptionurl"],"thumbnail":ii.get("thumburl"),"artist":r["artist"],"license":r["license"],"license_url":r["license_url"],"restrictions":r["restrictions"],
            "status":"rights_review" if not r["metadata_pass"] else "identity_review" if identity["state"]!="supported" else "visual_review",
            "metadata_pass":r["metadata_pass"]}

def images_for(files):
    pages={}
    for part in batches(list(files.values()),25):
        if not part:continue
        d=request(COMMONS,{"action":"query","titles":"|".join("File:"+c["file"] for c in part),"prop":"imageinfo","iiprop":"url|size|mime|extmetadata","iiextmetadatafilter":"Artist|LicenseShortName|LicenseUrl|Restrictions","iiurlwidth":320,"format":"json"})
        for p in d.get("query",{}).get("pages",{}).values():pages[key(p.get("title"))]=p
    return pages

def wiki_pages(entities,lang):
    titles={q:e.get("sitelinks",{}).get(lang+"wiki",{}).get("title") for q,e in entities.items()}
    out={}
    for part in batches([(q,t) for q,t in titles.items() if t],10):
        d=request("https://"+lang+".wikipedia.org/w/api.php",{"action":"query","titles":"|".join(t for q,t in part),"prop":"pageimages|images|pageprops","piprop":"name","pilicense":"free","imlimit":500,"ppprop":"wikibase_item","format":"json"})
        for p in d.get("query",{}).get("pages",{}).values():
            q=p.get("pageprops",{}).get("wikibase_item")
            if q in dict(part):out[q]=p
    return out

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--panel",type=pathlib.Path,required=True)
    parser.add_argument("--output",type=pathlib.Path,default=pathlib.Path("photo-exceptional"))
    a=parser.parse_args()
    panel=[p for p in json.loads(a.panel.read_text()) if p["rarity"]=="exceptionnelle"]
    if len(panel)!=466 or len({p["id"] for p in panel})!=466:raise ValueError("Unexpected frozen Atlas exceptional panel")
    a.output.mkdir(parents=True,exist_ok=True)
    feedback={}
    for path in pathlib.Path("scripts").glob("photo_calibration_*.json"):
        for e in json.loads(path.read_text())["entries"]:feedback[(str(e["place_id"]),key(e["file"]))]=e
    grouped=collections.defaultdict(list)
    for p in panel:
        if re.fullmatch(r"Q\d+",str(p.get("qid") or "")):grouped[p["qid"]].append(p)
    rows=[];errors=[]
    def save():
        status=collections.Counter()
        for row in rows:
            status["with_frwiki"]+=bool(row.get("frwiki"))
            status["with_frwiki_primary"]+=bool(row.get("frwiki_primary"))
            status["with_candidate"]+=bool(row["candidates"])
            status["with_licensed_candidate"]+=any(c["metadata_pass"] for c in row["candidates"])
            status["with_visual_review_candidate"]+=any(c["status"]=="visual_review" for c in row["candidates"])
            status["with_identity_review_candidate"]+=any(c["status"]=="identity_review" for c in row["candidates"])
            status["with_rights_review_candidate"]+=any(c["status"]=="rights_review" for c in row["candidates"])
        summary={"missing_exceptional_panel":len(panel),"linked_places":sum(map(len,grouped.values())),"processed":len(rows),"publication_approved":0,**status,"errors":errors,
                 "note":"Candidates only; article images may depict a different subject. Unlinked places require separate discovery. Photo licenses checked through Commons metadata, not visual or independent rights clearance."}
        (a.output/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2))
        (a.output/"candidates.json").write_text(json.dumps(rows,ensure_ascii=False,separators=(",",":")))
        print(summary,flush=True)
    for chunk in batches(sorted(grouped),20):
        try:
            entities=request(WIKIDATA,{"action":"wbgetentities","ids":"|".join(chunk),"props":"claims|labels|aliases|sitelinks","languages":"fr","sitefilter":"frwiki|enwiki|commonswiki","format":"json"}).get("entities",{})
            fr=wiki_pages(entities,"fr")
            en=wiki_pages({q:e for q,e in entities.items() if not fr.get(q)},"en")
            for q in chunk:
                entity=entities.get(q,{})
                fs={}
                for file in claims(entity,"P18"):add_file(fs,file,"wikidata_P18")
                wiki_files(fs,fr.get(q,{}),"fr",q)
                wiki_files(fs,en.get(q,{}),"en",q)
                # First evaluate article/P18 photos. Use linked Commons gallery as fallback.
                ordered=sorted(fs.values(),key=lambda c:min(SOURCE_ORDER[s] for s in c["sources"]))[:8]
                first={key(c["file"]):c for c in ordered}
                pages=images_for(first)
                for p in grouped[q]:
                    ident=entity_identity(p,entity)
                    def inspect(c,ps):return inspect_file(c,ps.get(key(c["file"]),{}),ident,feedback.get((p["id"],key(c["file"])),{}))
                    found=[x for c in ordered if (x:=inspect(c,pages))]
                    if not any(x["metadata_pass"] for x in found):
                        cats=[v for v in claims(entity,"P373") if isinstance(v,str) and v]
                        ct=entity.get("sitelinks",{}).get("commonswiki",{}).get("title","")
                        if ct.startswith("Category:"):cats.append(ct.removeprefix("Category:"))
                        extra={}
                        if cats:
                            d=request(COMMONS,{"action":"query","list":"categorymembers","cmtitle":"Category:"+cats[0].removeprefix("Category:"),"cmtype":"file","cmlimit":10,"format":"json"})
                            for member in d.get("query",{}).get("categorymembers",[]):add_file(extra,member.get("title"),"commons_category")
                            extra={k:c for k,c in extra.items() if k not in first}
                            ep=images_for(extra)
                            found.extend(x for c in extra.values() if (x:=inspect(c,ep)))
                    rows.append({"id":p["id"],"name":p["name"],"qid":q,"identity":ident,"frwiki":entity.get("sitelinks",{}).get("frwiki",{}).get("title"),
                                 "frwiki_primary":fr.get(q,{}).get("pageimage"),"candidates":found})
            save()
        except (OSError,ValueError,RuntimeError,KeyError) as e:
            errors.append({"chunk":chunk,"error":str(e)[:250]});save();raise
    save()
if __name__=="__main__":main()
