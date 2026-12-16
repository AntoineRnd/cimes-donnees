"""National V4 photo discovery. Reuse verified geotag index and OSM identities.
All four families are planned nationally. Network phases checkpoint every batch.
Candidates are never approved or published automatically."""
import argparse,collections,hashlib,json,math,pathlib,re,time,urllib.parse
import numpy as np
from photo_v4_spatial_pilot import load_index,sphere,chord,tokens,RADII
from photo_v4_join_pilot import load_catalogue,BatchAPI,COMMONS,WD,chunks,file_key,licence,photo_name,values
from photo_v4_recover import coords,load_frozen,distance
from photo_v4_heritage_pilot import norm
from rarity_frozen_delivery import EXPECTED
FAMILIES=("chateau","chapelle","lac","cascade","autres_categories")
LABELS=("classique","remarquable","exceptionnelle")
def save(path,obj):
    tmp=path.with_suffix(".tmp");tmp.write_text(json.dumps(obj,ensure_ascii=False,separators=(",",":")));tmp.replace(path)
def cat_name(value):
    if not isinstance(value,str):return None
    v=urllib.parse.unquote(value.strip()).replace("_"," ")
    if v.startswith("https://commons.wikimedia.org/wiki/Category:"):v=v.split("Category:",1)[1]
    elif v.startswith("Category:"):v=v[9:]
    else:return None
    return v.strip() if v.strip() and "|" not in v and ";" not in v else None
def qid(value):
    return value if isinstance(value,str) and re.fullmatch(r"Q[1-9]\d*",value) else None
def family(place):
    return place.get("c") if place.get("c") in FAMILIES[:4] else "autres_categories"
def plan(a):
    a.output.mkdir(parents=True,exist_ok=True)
    rarity=load_frozen(a.registry,EXPECTED);assert collections.Counter(rarity.values())=={0:122109,1:56086,2:3532}
    places=load_catalogue(a.catalogue);assert set(rarity)<=set(places)
    source=json.loads(a.osm.read_text());osm={r["id"]:r["tags"] for r in source if r["identity"]=="confirmed"}
    del source
    tree,ids,lat,lon,kind,primary=load_index(a.index)
    out={f:[] for f in FAMILIES};counts=collections.Counter()
    for k,tier in rarity.items():
        p=places[k]
        if p.get("img"):continue
        f=family(p);tags=osm.get(k,{})
        cats=sorted({c for v in str(tags.get("wikimedia_commons","")).split(";") if (c:=cat_name(v))})
        wd=qid(p.get("wd")) or qid(tags.get("wikidata"))
        if f=="autres_categories" and not cats and not wd:continue
        row={"id":k,"name":p.get("n"),"rarity":LABELS[tier],"type":p.get("c"),"lat":p.get("lat"),"lon":p.get("lon"),"qid":wd,"categories":cats,"nearby":[]}
        if f!="autres_categories" and (pt:=coords(p)):
            r=RADII[f];hit={}
            for i in tree.query_ball_point(sphere([pt[0]],[pt[1]])[0],chord(r)):
                d=distance(pt,(lat[i],lon[i]))
                if d>r:continue
                h={"pageid":ids[i],"distance_m":round(d,1),"coordinate_type":kind[i]}
                old=hit.get(ids[i])
                if old is None or d<old["distance_m"]:hit[ids[i]]=h
            row["nearby_total"]=len(hit)
            row["nearby"]=sorted(hit.values(),key=lambda x:(x["distance_m"],x["pageid"]))[:20]
        out[f].append(row)
        counts[f]+=1
    # Reconstruct the exact 150 existing-photo witnesses from the first pilot.
    deps=json.loads(a.departments.read_text());seen=set();controls=[]
    for dep,keys in deps["departments"].items():
        sub=[k for k in keys if k in rarity and k not in seen and places[k].get("c") in RADII and coords(places[k])]
        seen.update(sub);existing=[k for k in sub if places[k].get("img")]
        existing.sort(key=lambda k:hashlib.sha256(k.encode()).hexdigest())
        controls.extend({"id":k,"name":places[k]["n"],"file":places[k]["img"],"type":places[k]["c"],"lat":places[k]["lat"],"lon":places[k]["lon"]} for k in existing[:75])
    assert len(controls)==150,len(controls)
    save(a.output/"controls.json",controls)
    previous=json.loads(a.previous.read_text())
    # Explicitly revisit every prior shortlisted page, including unavailable metadata.
    save(a.output/"prior-pilot-pages.json",sorted({h["pageid"] for r in previous for h in r["nearest"][:2]}))
    for f,rows in out.items():
        rows.sort(key=lambda r:({"exceptionnelle":0,"remarquable":1,"classique":2}[r["rarity"]],r["id"]))
        save(a.output/(f+".json"),rows)
    summary={f:{"places":len(rows),"spatial_places":sum(bool(r["nearby"]) for r in rows),"spatial_edges":sum(len(r["nearby"]) for r in rows),"osm_category_places":sum(bool(r["categories"]) for r in rows),"qid_places":sum(bool(r["qid"]) for r in rows),"by_rarity":dict(collections.Counter(r["rarity"] for r in rows))} for f,rows in out.items()}
    save(a.output/"plan-summary.json",{"registry":EXPECTED,"families":summary,"controls":len(controls),"prior_pageids":len(json.loads((a.output/"prior-pilot-pages.json").read_text())),"published":0})
    print("NATIONAL_PHOTO_PLAN",json.dumps(summary,ensure_ascii=False),flush=True)

def merge_pages(dst,j):
    for pg in j.get("query",{}).get("pages",{}).values():
        if not pg.get("pageid"):continue
        k=str(pg["pageid"]);old=dst.setdefault(k,{})
        for key,val in pg.items():
            if key=="categories":
                old[key]=list({v["title"]:v for v in old.get(key,[])+val}.values())
            elif key=="imageinfo":
                if val:old[key]=val
            else:old[key]=val
def query_all(api,params,deadline):
    """Continue all properties; an interrupted batch is explicitly incomplete."""
    pages={};cont={};complete=False
    while time.monotonic()<deadline and not api.paused:
        j=api(COMMONS,{**params,**cont})
        if not j:break
        merge_pages(pages,j)
        if "continue" not in j:
            complete=True;break
        cont=j["continue"]
    return pages,complete
def load_json(p,default):
    return json.loads(p.read_text()) if p.exists() else default
def category_files(api,cat,deadline):
    out={};cont={}
    # Up to 100 actual file members per known subject category, explicitly report truncation.
    while len(out)<100 and time.monotonic()<deadline and not api.paused:
        j=api(COMMONS,{"action":"query","list":"categorymembers","cmtitle":"Category:"+cat,"cmtype":"file","cmnamespace":"6","cmlimit":"100",**cont})
        if not j:return out,"unavailable"
        for m in j.get("query",{}).get("categorymembers",[]):
            if photo_name(m["title"]):out[str(m["pageid"])]=m["title"]
        cont=j.get("continue",{})
        if not cont:return out,"complete"
    return out,"truncated_or_pending"
def name_match(name,text):
    wanted=tokens(name)
    return bool(wanted) and wanted<=tokens(text)
def rank(place,p,edge,category):
    title=p.get("title","");cats=[c["title"].removeprefix("Category:") for c in p.get("categories",[])]
    title_match=name_match(place["name"],title)
    category_match=any(name_match(place["name"],c) for c in cats)
    exact_cat=bool(category)
    if not (title_match or category_match or exact_cat):return None
    score=60*exact_cat+35*title_match+30*category_match
    if edge:
        r=RADII.get(place["type"],10000);score+=20*max(0,1-edge["distance_m"]/r)
        if edge["coordinate_type"]=="object":score+=5
    # An image explicitly labelled as taken from the named place is not
    # necessarily a view of that place; retain for human review, never publish.
    if re.search(r"\b(blason|coat of arms|map|carte|logo|plan|plaque|painting|gravure)\b",norm(title)):score-=40
    return round(score,3),title_match,category_match
META={"action":"query","prop":"imageinfo|categories","cllimit":"max","clshow":"!hidden","iiprop":"url|size|mime|extmetadata","iiextmetadatafilter":"Artist|LicenseShortName|LicenseUrl|Restrictions","iilimit":"1"}
def fetch_metadata(api,ids,path,deadline):
    rows=load_json(path,{})
    done={k for k,v in rows.items() if v.get("complete")}
    pending=[str(k) for k in dict.fromkeys(ids) if str(k) not in done]
    for group in chunks(pending,50):
        if time.monotonic()>=deadline or api.paused:break
        pages,complete=query_all(api,{**META,"pageids":"|".join(group)},deadline)
        for k in group:
            rows[k]={"complete":complete,"page":pages.get(k)}
        # Cache raw successful responses immediately via BatchAPI; write progress
        # periodically, including the final partial batch.
        if len(rows)%500<50 or not complete:save(path,rows)
        if not complete:break
    save(path,rows)
    return rows
def audit_controls(a,api,deadline):
    controls=json.loads((a.plan/"controls.json").read_text());pages={};names={}
    for group in chunks([str(r["file"]).removeprefix("File:") for r in controls],50):
        j=api(COMMONS,{"action":"query","titles":"|".join("File:"+n for n in group),"redirects":"1","prop":"coordinates","coprimary":"all","colimit":"max"})
        q=j.get("query",{})
        for pg in q.get("pages",{}).values():
            if pg.get("ns")==6 and pg.get("pageid"):
                pages[pg["pageid"]]=pg;names[file_key(pg["title"])]=pg["pageid"]
        for e in q.get("normalized",[])+q.get("redirects",[]):
            if file_key(e["to"]) in names:names[file_key(e["from"])]=names[file_key(e["to"])]
    # Read full geotag index once, including coordinates beyond each radius.
    import gzip
    indexed=collections.defaultdict(list);wanted=set(pages)
    with gzip.open(a.index,"rt") as stream:
        for line in stream:
            pid,lat,lon,kind,primary=json.loads(line)
            if pid in wanted:indexed[pid].append((lat,lon,kind))
    rows=[]
    for r in controls:
        pid=names.get(file_key(r["file"]));pg=pages.get(pid,{})
        ds=[distance(coords(r),(x[0],x[1])) for x in indexed.get(pid,[])]
        if ds:status="within_radius" if min(ds)<=RADII[r["type"]] else "indexed_outside_radius"
        elif not pid:status="file_unresolved"
        elif pg.get("coordinates"):status="coordinates_not_in_france_index"
        else:status="no_coordinates_reported_by_api"
        rows.append({**r,"pageid":pid,"status":status,"nearest_index_m":round(min(ds)) if ds else None})
    save(a.output/"control-diagnosis.json",rows)
    print("CONTROL_DIAGNOSIS",dict(collections.Counter(r["status"] for r in rows)),flush=True)
    # Retry all old pilot page IDs, including those absent from the first response.
    old=fetch_metadata(api,json.loads((a.plan/"prior-pilot-pages.json").read_text()),a.output/"prior-pilot-metadata.json",deadline)
    print("PRIOR_METADATA",json.dumps(dict(collections.Counter("pending" if not v["complete"] else ("imageinfo" if (v["page"] or {}).get("imageinfo") else "not_file_or_no_imageinfo") for v in old.values()))),flush=True)
def process(a):
    a.output.mkdir(parents=True,exist_ok=True);start=time.monotonic();deadline=start+a.minutes*60
    rows=json.loads((a.plan/(a.family+".json")).read_text())
    api=BatchAPI(a.output/"commons-cache",budget=100000)
    wd=BatchAPI(a.output/"wikidata-cache",budget=100000)
    if a.family=="chateau" and not (a.output/"control-diagnosis.json").exists():audit_controls(a,api,deadline)
    qids=list(dict.fromkeys(r["qid"] for r in rows if r["qid"]))
    entities=load_json(a.output/"wikidata.json",{})
    for group in chunks([] if a.skip_wikidata else [q for q in qids if q not in entities],50):
        if time.monotonic()>=deadline or wd.paused:break
        j=wd(WD,{"action":"wbgetentities","ids":"|".join(group),"props":"claims"})
        if not j:break
        for q in group:
            e=j.get("entities",{}).get(q)
            if e is None:continue
            entities[q]={"P373":values(e,"P373"),"P18":values(e,"P18")}
        if len(entities)%500<50:save(a.output/"wikidata.json",entities)
    save(a.output/"wikidata.json",entities)
    category_map=collections.defaultdict(list)
    for r in rows:
        cats=set(r["categories"])
        cats.update(c for v in entities.get(r["qid"],{}).get("P373",[]) if isinstance(v,str) and (c:=cat_name("Category:"+v)))
        r["categories"]=sorted(cats)
        for cat in cats:category_map[cat].append(r["id"])
    # Spatial metadata first: every shortlisted page, deduplicated.
    spatial=list(dict.fromkeys(h["pageid"] for r in rows for h in r["nearby"]))
    meta=fetch_metadata(api,spatial,a.output/"metadata.json",deadline)
    category_members=load_json(a.output/"category-members.json",{})
    for cat in sorted(category_map):
        if time.monotonic()>=deadline or api.paused:break
        if category_members.get(cat,{}).get("status")=="complete":continue
        files,status=category_files(api,cat,deadline)
        category_members[cat]={"files":files,"status":status}
        if len(category_members)%50==0 or status=="unavailable":save(a.output/"category-members.json",category_members)
        if status=="unavailable" and api.paused:break
    save(a.output/"category-members.json",category_members)
    # Pre-rank category members using exact category and filename, then request
    # metadata for up to 20 per category; final max 3 per place.
    cat_ids={}
    for r in rows:
        selected={}
        for cat in r["categories"]:
            files=category_members.get(cat,{}).get("files",{})
            best=sorted(files,key=lambda k:(not name_match(r["name"],files[k]),bool(re.search(r"\b(blason|logo|map|carte|plan|plaque)\b",norm(files[k]))),int(k)))[:20]
            for k in best:selected[k]=cat
        cat_ids[r["id"]]=selected
    meta=fetch_metadata(api,list(dict.fromkeys(k for selected in cat_ids.values() for k in selected)),a.output/"metadata.json",deadline)
    results=[];by=collections.defaultdict(collections.Counter)
    for r in rows:
        t=by[r["rarity"]];t["places"]+=1
        edges={str(h["pageid"]):h for h in r["nearby"]}
        candidates=[];status=collections.Counter()
        for k in set(edges)|set(cat_ids[r["id"]]):
            m=meta.get(k,{})
            if not m.get("complete"):status["metadata_pending"]+=1;continue
            p=m.get("page") or {}
            if p.get("ns")!=6 or not p.get("imageinfo"):status["nonfile_or_no_imageinfo"]+=1;continue
            edge=edges.get(k);cat=cat_ids[r["id"]].get(k);ii=p["imageinfo"][0];rights=licence(ii.get("extmetadata",{}))
            evidence=rank(r,p,edge,cat)
            if not evidence:status["identity_unconfirmed"]+=1;continue
            if not rights:status["licence_unconfirmed"]+=1;continue
            if min(ii.get("width",0),ii.get("height",0))<400 or ii.get("mime") not in ("image/jpeg","image/png","image/webp"):status["image_quality_hold"]+=1;continue
            score,tm,cm=evidence
            candidates.append({"pageid":k,"file":p["title"].removeprefix("File:"),"score":score,"title_match":tm,"category_match":cm,"exact_category":cat,"spatial":edge,"page":ii.get("descriptionurl"),"url":ii.get("url"),**rights,"status":"candidate_pending_visual_review"})
        best=sorted(candidates,key=lambda x:(-x["score"],x["pageid"]))[:3]
        if best:t["candidate_places"]+=1
        t["metadata_pending_edges"]+=status["metadata_pending"]
        results.append({"id":r["id"],"name":r["name"],"rarity":r["rarity"],"type":r["type"],"categories":r["categories"],"qid":r["qid"],"wikidata_p18":entities.get(r["qid"],{}).get("P18",[]),"candidate_count":len(candidates),"candidates":best,"statuses":dict(status)})
    save(a.output/"results.json",results)
    # Deterministic human audit sample. Precision cannot be measured without visual review.
    sample=sorted([r for r in results if r["candidates"]],key=lambda r:hashlib.sha256(r["id"].encode()).hexdigest())[:100]
    save(a.output/"visual-review-sample.json",sample)
    all_ids={str(k) for k in spatial}|{k for selected in cat_ids.values() for k in selected}
    missing_meta=sum(not meta.get(k,{}).get("complete") for k in all_ids)
    summary={"family":a.family,"by_rarity":{k:dict(v) for k,v in by.items()},"places":len(rows),"spatial_pages":len(spatial),"known_categories":len(category_map),"category_statuses":dict(collections.Counter(v["status"] for v in category_members.values())),"category_pending":len(set(category_map)-set(category_members)),"qid_total":len(qids),"wikidata_deferred":a.skip_wikidata,"qid_pending":len(set(qids)-set(entities)),"metadata_pages":len(all_ids),"metadata_pending":missing_meta,"candidate_places":sum(bool(r["candidates"]) for r in results),"visual_sample":len(sample),"precision":None,"commons_calls":api.calls,"wikidata_calls":wd.calls,"commons_errors":api.errors,"wikidata_errors":wd.errors,"elapsed_seconds":round(time.monotonic()-start,1),"validated":0,"published":0,"displayed":0}
    save(a.output/"summary.json",summary)
    print("NATIONAL_FAMILY",json.dumps(summary,ensure_ascii=False),flush=True)
    if missing_meta or summary["category_pending"] or summary["qid_pending"] or api.errors or wd.errors:
        print("PARTIAL: preserved checkpoints; no claim of complete search",flush=True)
    # Separate Commons completion from the deferred Wikidata source. Never
    # treat pending P373/P18 as evidence that no image exists.
    assert not api.errors and not missing_meta and not summary["category_pending"],"Incomplete Commons family; inspect retained checkpoints"
    if not a.skip_wikidata:
        assert not wd.errors and not summary["qid_pending"],"Incomplete Wikidata family; inspect retained checkpoints"
def main():
    p=argparse.ArgumentParser();p.add_argument("mode",choices=["plan","process"])
    for arg in ("catalogue","registry","osm","index","departments","previous","plan","output"):
        p.add_argument("--"+arg,type=pathlib.Path)
    p.add_argument("--family",choices=FAMILIES);p.add_argument("--minutes",type=int,default=80);p.add_argument("--skip-wikidata",action="store_true")
    a=p.parse_args()
    if a.mode=="plan":plan(a)
    else:process(a)
if __name__=="__main__":main()
