"""Photo discovery only for the remaining exceptional cards.
Rank by subject evidence, never by licensing. Store source-page references only.
No downloads, publication, catalogue modifications or rarity changes.
"""
import argparse,collections,json,pathlib,re
from photo_priority_audit import digest
from photo_reference_proposals import request,rights,key,norm,distance_m,COMMONS,WIKIDATA
from photo_national_batch import batches,claims
from photo_exceptional_pilot import RASTER,NONPHOTO,entity_identity

EXPECTED="8c27620e3c239a52cdc05532b655672eaa618e4ecc228d01a9424ed1e9efe337"
ORDER={"wikidata_P18":0,"article_primary":1,"commons_category":2,"title_search":3,"article_secondary":4,"nearby":5}
def panel(candidate,audit):
    if digest(candidate)!=EXPECTED or len(candidate)!=181727:raise ValueError("Unexpected rarity candidate")
    out=[p for p in audit if candidate.get(p["id"])=="exceptionnelle"]
    if len(out)!=42 or len({p["id"] for p in out})!=42:raise ValueError("Unexpected missing photo panel")
    return out
def add(files,host,file,source):
    if not isinstance(file,str):return
    file=file.removeprefix("File:").removeprefix("Fichier:")
    if not RASTER.search(file) or NONPHOTO.search(norm(file)):return
    k=(host,key(file))
    row=files.setdefault(k,{"host":host,"file":file,"sources":[]})
    if source not in row["sources"]:row["sources"].append(source)
def wiki(files,lang,title,q):
    api="https://"+lang+".wikipedia.org/w/api.php"
    d=request(api,{"action":"query","titles":title,"prop":"pageimages|images|pageprops","piprop":"name","pilicense":"any","imlimit":50,"ppprop":"wikibase_item","redirects":1,"format":"json"})
    for p in d.get("query",{}).get("pages",{}).values():
        if p.get("pageprops",{}).get("wikibase_item")!=q:continue
        add(files,api,p.get("pageimage"),"article_primary")
        for im in p.get("images",[]):add(files,api,im.get("title"),"article_secondary")
def search_commons(files,p):
    title=(p.get("name") or "").strip()
    if title:
        d=request(COMMONS,{"action":"query","list":"search","srnamespace":6,"srsearch":'"'+title.replace('"',"")+'"',"srlimit":20,"format":"json"})
        for x in d.get("query",{}).get("search",[]):add(files,COMMONS,x.get("title"),"title_search")
    if p.get("lat") is not None and p.get("lon") is not None:
        d=request(COMMONS,{"action":"query","list":"geosearch","gsnamespace":6,"gscoord":f'{p["lat"]}|{p["lon"]}',"gsradius":1000 if p.get("category")=="sommet" else 350,"gslimit":25,"format":"json"})
        for x in d.get("query",{}).get("geosearch",[]):add(files,COMMONS,x.get("title"),"nearby")
def candidate(p,f,page,identity):
    ii=next(iter(page.get("imageinfo",[])),{})
    if ii.get("mime") not in ("image/jpeg","image/png","image/webp") or min(ii.get("width",0),ii.get("height",0))<150 or not ii.get("descriptionurl"):return None
    r=rights(ii.get("extmetadata",{}))
    d=[]
    for c in page.get("coordinates",[]):
        try:d.append(distance_m(p["lat"],p["lon"],c["lat"],c["lon"]))
        except (KeyError,ValueError,TypeError):pass
    name=norm(p.get("name"));title=norm(page.get("title"))
    exact=bool(name and " "+name+" " in " "+title+" ")
    sources=f["sources"]
    direct=any(x in sources for x in ("wikidata_P18","article_primary"))
    named_near=bool(exact and d and min(d)<=1000)
    # Metadata corroboration is not a visual judgment or legal approval.
    strength="direct_subject_review" if direct and identity.get("state")!="conflict" else "name_and_location_review" if named_near else "manual_subject_review"
    return {"file":page.get("title",f["file"]),"source_page":ii["descriptionurl"],"sources":sources,"name_match":exact,"photo_geotag_m":round(min(d)) if d else None,"subject_evidence":strength,"license_metadata":r,"publication_approved":False}
def main():
    a=argparse.ArgumentParser()
    for arg in ("candidate","audit","output"):a.add_argument("--"+arg,type=pathlib.Path,required=True)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    places=panel(json.loads(args.candidate.read_text()),json.loads(args.audit.read_text()))
    qids=sorted({p["qid"] for p in places if re.fullmatch(r"Q\d+",str(p.get("qid") or ""))})
    entities={};errors=[]
    for part in batches(qids,20):
        entities.update(request(WIKIDATA,{"action":"wbgetentities","ids":"|".join(part),"props":"claims|labels|aliases|sitelinks","languages":"fr","sitefilter":"frwiki|enwiki|dewiki|itwiki|eswiki|commonswiki","format":"json"}).get("entities",{}))
    rows=[]
    for p in places:
        files={};e=entities.get(p.get("qid"),{});ident=entity_identity(p,e)
        def attempt(label,fn):
            try:fn()
            except (OSError,ValueError,RuntimeError,KeyError) as err:errors.append({"id":p["id"],"stage":label,"error":str(err)[:200]})
        for f in claims(e,"P18"):add(files,COMMONS,f,"wikidata_P18")
        for lang in ("fr","en","de","it","es"):
            title=e.get("sitelinks",{}).get(lang+"wiki",{}).get("title")
            if title:attempt(lang,lambda:wiki(files,lang,title,p["qid"]))
        cats=[x for x in claims(e,"P373") if isinstance(x,str) and x]
        ct=e.get("sitelinks",{}).get("commonswiki",{}).get("title","")
        if ct.startswith("Category:"):cats.append(ct.removeprefix("Category:"))
        for cat in list(dict.fromkeys(cats))[:2]:
            def category():
                d=request(COMMONS,{"action":"query","list":"categorymembers","cmtitle":"Category:"+cat.removeprefix("Category:"),"cmtype":"file","cmlimit":30,"format":"json"})
                for m in d.get("query",{}).get("categorymembers",[]):add(files,COMMONS,m.get("title"),"commons_category")
            attempt("category",category)
        attempt("search",lambda:search_commons(files,p))
        # Deduplicate across repositories by the resolved source-page URL.
        found={};groups=collections.defaultdict(list)
        for f in files.values():groups[f["host"]].append(f)
        for host,items in groups.items():
            items=sorted(items,key=lambda f:min(ORDER[s] for s in f["sources"]))[:60]
            for part in batches(items,20):
                def inspect():
                    d=request(host,{"action":"query","titles":"|".join("File:"+f["file"] for f in part),"prop":"imageinfo|coordinates","iiprop":"url|size|mime|extmetadata","iiextmetadatafilter":"Artist|LicenseShortName|LicenseUrl|Restrictions","format":"json"})
                    lookup={key(f["file"]):f for f in part}
                    for page in d.get("query",{}).get("pages",{}).values():
                        f=lookup.get(key(page.get("title")).removeprefix("fichier:"))
                        if not f:continue
                        c=candidate(p,f,page,ident)
                        if c:
                            old=found.setdefault(c["source_page"],c)
                            old["sources"]=sorted(set(old["sources"]+c["sources"]))
                attempt("metadata",inspect)
        ranking={"direct_subject_review":0,"name_and_location_review":1,"manual_subject_review":2}
        matches=sorted(found.values(),key=lambda x:(ranking[x["subject_evidence"]],min(ORDER[s] for s in x["sources"]),x["file"]))
        rows.append({"id":p["id"],"name":p["name"],"category":p.get("category"),"qid":p.get("qid"),"identity":ident,"candidates":matches})
        (args.output/"candidates.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2))
    report={"panel":len(places),"processed":len(rows),"with_candidate":sum(bool(r["candidates"]) for r in rows),"with_direct_or_name_location_candidate":sum(any(c["subject_evidence"]!="manual_subject_review" for c in r["candidates"]) for r in rows),"with_license_metadata_pass":sum(any(c["license_metadata"]["metadata_pass"] for c in r["candidates"]) for r in rows),"total_candidates":sum(len(r["candidates"]) for r in rows),"publication_approved":0,"errors":errors,"note":"Discovery count, not confirmed photo coverage. All rights and visual subject checks pending; no file downloads or changes to catalogue."}
    (args.output/"summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2));print("PHOTO_DISCOVERY",json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
