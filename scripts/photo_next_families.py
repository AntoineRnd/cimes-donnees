"""National, source-first search for the remaining CIMES families (no publication).
Reuse the immutable catalogue, OSM identifiers and existing Commons geotag index;
query WDQS in batches, then Commons metadata only for well-matched candidates.
"""
import argparse, collections, hashlib, json, math, pathlib, random, re, time, urllib.parse, urllib.request
from photo_v4_join_pilot import load_catalogue, BatchAPI, COMMONS, chunks, file_key, licence, photo_name
from photo_v4_recover import coords,load_frozen,distance
from photo_v4_spatial_pilot import load_index,sphere,chord
from photo_v4_national import cat_name,qid,fetch_metadata,category_files,query_all,save
from rarity_frozen_delivery import EXPECTED
from photo_v6_castle_selection import norm, STOP
from photo_families_v6 import COMMON_BAD,RELIGIOUS_INTERIOR_BAD,HOLD_IDS,rx,review

CLOSED={"chateau","chapelle","lac","cascade"}
SPECIAL={"sommet","grotte","fort","eglise"}
GROUPS=("sommet","grotte","fort","eglise","autres")
RELIGIOUS={"eglise","temple","mosquee","synagogue","oratoire","calvaire","abbaye","cathedrale","basilique"}
LABELS=("classique","remarquable","exceptionnelle")
RADIUS={"sommet":10000,"grotte":300,"fort":350,"eglise":180,"col":2000,"belvedere":600,"reserve":900,"parc":500,"ruines":300,"site":400,"cap":1000,"plage":700,"monument":200,"tour":200,"moulin":200,"pont":220}
TYPES={"sommet":r"monts?|mounts?|mountains?|pics?|peaks?|sommets?|dent|aiguilles?|cretes?|crags?|puy|tetes?|rocher|roche|cimes?|pointes?|grand|petit|massif",
       "grotte":r"grottes?|caves?|cavernes?|avens?|gouffres?|abris?|cavities",
       "fort":r"forts?|forteresses?|fortresses?|fortifications?|citadelles?|citadels?|batteries?|redoutes?|bunkers?",
       "eglise":r"eglises?|church(?:es)?|kirche|cathedrales?|cathedrals?|basiliques?|basilicas?|abbayes?|abbeys?",
       "temple":r"temples?|kirche|church(?:es)?","mosquee":r"mosquees?|mosques?","synagogue":r"synagogues?",
       "oratoire":r"oratoires?|oratories|chapelles?|chapels?","calvaire":r"calvaires?|croix|cross(?:es)?",
       "tour":r"tours?|towers?|donjons?","moulin":r"moulins?|mills?","pont":r"ponts?|bridges?",
       "fontaine":r"fontaines?|fountains?","parc":r"parcs?|parks?|jardins?|gardens?",
       "col":r"cols?|passes?|pass","belvedere":r"belvederes?|viewpoints?|panoramas?","ruines":r"ruines?|ruins?",
       "lavoir":r"lavoirs?|washhouses?","porte":r"portes?|gates?","monument":r"monuments?|memorials?|statues?",
       "source":r"sources?|springs?","arbre":r"arbres?|trees?","reserve":r"reserves?|nature reserve"}
GENERIC=set("grand grande petit petite mont monts sommet sommets montagne montagnes pic pics dent aiguille cime cimes tete pointe rocher roche fort grotte cave eglise church monument site parc source col tour arbre vieux vieille haut haute bas basse saint sainte notre dame".split())
BAD_EXTRA=r"portraits?|selfies?|personnes?|people|interieur|interior|plans? de situation|cartes? postales?|cartes? topographiques?|topographic maps?|blasons?|logos?|croquis|dessins?|graveures?|gravures?|miniatures?|panneaux?|information boards?|schematics?"
BUILDING_BAD=r"portails?|grilles?|escaliers?|balcons?|fenetres?|windows?|doors?|salles?|salons?|halls?|lobb(?:y|ies)|corniches?|entrees?|entrances?|depuis|view from"
def load(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def group(t):return t if t in SPECIAL else "autres"
def tokens(value):return {w for w in norm(str(value).replace("œ","oe").replace("Œ","OE")).split() if w not in STOP and w not in {"file","category","jpg","jpeg","png","webp","france","photo"} and not w.isdigit() and len(w)>1}
def matches(name,text):
    wanted=tokens(name);specific=wanted-GENERIC
    return bool(specific and (len(specific)>1 or len(next(iter(specific)))>=4) and wanted<=tokens(text))
def named_cat(name,cat):return bool(cat and matches(name,cat))
def bad_title(t,title):
    s=norm(str(title).replace("œ","oe").replace("Œ","OE"))
    if rx(COMMON_BAD+"|"+BAD_EXTRA).search(s):return True
    if rx(r"perimetre rnr|cartes?|maps?|plans?|interieur|interior|vitreaux|vitraux?|autels?|bustes?|frises?|cartouches?|enseignes?|plaques?|hdr|mountain and clouds").search(s):return True
    if t=="sommet" and rx(r"vue depuis|view from|vue du sommet|view from summit").search(s):return True
    if rx(r"jeff koons|le corbusier|villa savoye").search(s):return True
    if t in RELIGIOUS and rx(RELIGIOUS_INTERIOR_BAD+BUILDING_BAD).search(s):return True
    if t=="fort" and rx(BUILDING_BAD).search(s):return True
    return False
def identity(r,title,cats,exact,direct,edge):
    t=r["type"];names=[title]+cats
    named=any(matches(r["name"],x) for x in names) or named_cat(r["name"],exact)
    typed=any(rx(TYPES[t]).search(norm(x)) for x in names+[exact or ""]) if t in TYPES else True
    if bad_title(t,title):return None
    if t=="sommet":
        # A photograph can be taken from the valley, but its title/category must identify the summit.
        if not matches(r["name"],title):return None
    elif not (direct or (exact and (named or typed)) or (named and typed)):
        return None
    if edge and edge["distance_m"]>r["radius_m"]:return None
    score=100*bool(direct)+75*bool(exact)+40*matches(r["name"],title)+25*any(matches(r["name"],x) for x in cats)
    if edge:score+=20*max(0,1-edge["distance_m"]/r["radius_m"])+5*(edge["coordinate_type"]=="object")
    return round(score,3)
def direct_file(v):
    if not isinstance(v,str):return None
    if v.startswith("File:"):return photo_name(v)
    u=urllib.parse.urlparse(v)
    if u.hostname=="commons.wikimedia.org":
        path=urllib.parse.unquote(u.path)
        if path.startswith("/wiki/File:"):return photo_name(path[6:])
        if "/Special:FilePath/" in path:return photo_name(path.split("/Special:FilePath/",1)[1])
    if u.scheme or "/" in v:return None
    return photo_name(v)
def plan(a):
    rows=load_frozen(a.registry,EXPECTED);assert len(rows)==181727
    places=load_catalogue(a.catalogue);assert set(rows)<=set(places)
    holds=set(HOLD_IDS);approved=set()
    for f in a.approved.glob("*.json"):
        doc=load(f);approved.update(r["id"] for r in doc.get("photos",[]))
    tags={r["id"]:r["tags"] for r in load(a.osm) if r["identity"]=="confirmed"}
    tree,ids,lat,lon,kind,primary=load_index(a.index)
    out={g:[] for g in GROUPS};totals=collections.Counter()
    for k,tier in rows.items():
        p=places[k];t=p.get("c");name=p.get("n")
        if not t or not name or p.get("img") or k in approved or k in holds or t in CLOSED:continue
        totals[(t,LABELS[tier],"missing")]+=1
        osm=tags.get(k,{})
        cats=sorted({c for v in str(osm.get("wikimedia_commons","")).split(";") if (c:=cat_name(v))})
        wd=qid(p.get("wd")) or qid(osm.get("wikidata"))
        direct=sorted({f for v in str(osm.get("image","")).split(";") if (f:=direct_file(v))})
        # The classic tier is opportunistic; without an exact source, do not spend a national pass on it.
        if tier==0 and not (wd or cats or direct):continue
        pt=coords(p)
        radius=RADIUS.get(t,240)
        nearby=[];total=0
        # Spatial search is nationwide for notable locations; direct identifiers also serve classics.
        if pt and tier>0:
            allhits={}
            for i in tree.query_ball_point(sphere([pt[0]],[pt[1]])[0],chord(radius)):
                d=distance(pt,(lat[i],lon[i]))
                if d>radius:continue
                h={"pageid":ids[i],"distance_m":round(d,1),"coordinate_type":kind[i]}
                old=allhits.get(ids[i])
                if old is None or d<old["distance_m"]:allhits[ids[i]]=h
            hit=sorted(allhits.values(),key=lambda x:(x["distance_m"],x["pageid"]))
            total=len(hit)
            if t=="sommet":
                # Preserve four distance bands, so camera positions in the valley are not
                # displaced solely by near-summit files. Cap to 120 preliminary files.
                for lo,hi in ((0,500),(500,2000),(2000,5000),(5000,10000.01)):
                    nearby.extend([h for h in hit if lo<=h["distance_m"]<hi][:30])
            else:nearby=hit[:20]
        out[group(t)].append({"id":k,"name":name,"type":t,"rarity":LABELS[tier],"lat":p.get("lat"),"lon":p.get("lon"),"qid":wd,"categories":cats,"direct_files":direct,"nearby":nearby,"nearby_total":total,"radius_m":radius,"start_date":str(osm.get("start_date",""))})
    a.out.mkdir(parents=True,exist_ok=True)
    stats={}
    for g,rs in out.items():
        rs.sort(key=lambda r:({"exceptionnelle":0,"remarquable":1,"classique":2}[r["rarity"]],r["id"]))
        save(a.out/(g+".json"),rs);stats[g]={"planned":len(rs),"by_type":dict(collections.Counter(r["type"] for r in rs)),"by_rarity":dict(collections.Counter(r["rarity"] for r in rs)),"qid":sum(bool(r["qid"]) for r in rs),"spatial_places":sum(bool(r["nearby"]) for r in rs),"spatial_truncated":sum(r["nearby_total"]>len(r["nearby"]) for r in rs)}
    save(a.out/"summary.json",{"planned":stats,"missing_by_type_rarity":[[t,l,n] for (t,l,_),n in sorted(totals.items())],"validated":0,"published":0})
    print("NEXT_PLAN",json.dumps(stats,ensure_ascii=False),flush=True)

def wdqs(rows,out,deadline):
    wanted=list(dict.fromkeys(r["qid"] for r in rows if r["qid"]))
    data={};errors=[]
    for batch in chunks(wanted,200):
        if time.monotonic()>=deadline:break
        assert all(re.fullmatch(r"Q[1-9]\d*",q) for q in batch)
        query="SELECT ?item ?image ?cat WHERE { VALUES ?item { "+" ".join("wd:"+q for q in batch)+" } OPTIONAL { ?item wdt:P18 ?image. } OPTIONAL { ?item wdt:P373 ?cat. } }"
        req=urllib.request.Request("https://query.wikidata.org/sparql",data=urllib.parse.urlencode({"query":query,"format":"json"}).encode(),headers={"User-Agent":"CIMES-PhotoAudit/7.0 (https://github.com/AntoineRnd/cimes-donnees; read-only batch)","Accept":"application/sparql-results+json"})
        try:
            time.sleep(1.0)
            with urllib.request.urlopen(req,timeout=65) as resp:j=json.load(resp)
            bind=j["results"]["bindings"];temp={q:{"categories":[],"files":[]} for q in batch}
            for item in bind:
                q=item["item"]["value"].rsplit("/",1)[-1]
                if q not in temp:continue
                if "cat" in item:
                    c=cat_name("Category:"+item["cat"]["value"])
                    if c:temp[q]["categories"].append(c)
                if "image" in item:
                    f=direct_file(item["image"]["value"])
                    if f:temp[q]["files"].append(f)
            data.update(temp);save(out/"wikidata.json",data)
        except Exception as e:
            errors.append(str(e)[:250]);print("WDQS paused, fallback to Commons:",errors[-1],flush=True);break
    save(out/"wikidata.json",data)
    return data,{"wanted":len(wanted),"completed":len(data),"pending":len(wanted)-len(data),"errors":errors}

def search(a):
    rows=load(a.plan/(a.group+".json"));a.out.mkdir(parents=True,exist_ok=True)
    start=time.monotonic();deadline=start+a.minutes*60
    # Allocate only a small portion to a potentially overloaded WDQS.
    entities,wd=wdqs(rows,a.out,min(deadline,start+15*60))
    api=BatchAPI(a.out/"cache",budget=12000)
    linked_deadline=start+a.minutes*60*0.52
    spatial_deadline=start+a.minutes*60*0.78
    cats=collections.defaultdict(dict);direct=collections.defaultdict(set)
    for r in rows:
        e=entities.get(r["qid"],{})
        r["categories"]=sorted(set(r["categories"]+e.get("categories",[])))
        r["direct_files"]=sorted(set(r["direct_files"]+e.get("files",[])))
    # First get the exact named sources. Even if the spatial pass is partial, preserve them.
    allfiles=list(dict.fromkeys("File:"+f for r in rows for f in r["direct_files"]))
    filename_ids={};direct_titles_processed=0
    for batch in chunks(allfiles,50):
        if api.paused or time.monotonic()>=linked_deadline:break
        j=api(COMMONS,{"action":"query","titles":"|".join(batch),"redirects":"1"})
        if not j:break
        direct_titles_processed+=len(batch)
        q=j.get("query",{})
        mapped={file_key(p["title"]):str(p["pageid"]) for p in q.get("pages",{}).values() if p.get("ns")==6 and p.get("pageid",0)>0}
        for e in reversed(q.get("normalized",[])+q.get("redirects",[])):
            if file_key(e["to"]) in mapped:mapped[file_key(e["from"])]=mapped[file_key(e["to"])]
        filename_ids.update(mapped)
    for r in rows:
        direct[r["id"]].update(filename_ids[file_key(f)] for f in r["direct_files"] if file_key(f) in filename_ids)
    cat_files={};cat_status={}
    for cat in sorted({c for r in rows for c in r["categories"]}):
        if api.paused or time.monotonic()>=linked_deadline:break
        files,status=category_files(api,cat,linked_deadline);cat_files[cat]=files;cat_status[cat]=status
        if status=="unavailable" and api.paused:break
    save(a.out/"category-members.json",{c:{"files":v,"status":cat_status[c]} for c,v in cat_files.items()})
    for r in rows:
        for cat in r["categories"]:
            files=cat_files.get(cat,{})
            filtered=[k for k,v in files.items() if not bad_title(r["type"],v)]
            best=sorted(filtered,key=lambda k:(not matches(r["name"],files[k]),int(k)))[:20]
            for k in best:cats[r["id"]][str(k)]=cat
    linked=list(dict.fromkeys(k for r in rows for k in list(direct[r["id"]])+list(cats[r["id"]])))
    meta=fetch_metadata(api,linked,a.out/"metadata.json",linked_deadline)
    # Spatial preliminary titles/categories in deduplicated batches: no expensive licence
    # checks for files which cannot be tied to the place. Keep completed evidence only.
    spatial=list(dict.fromkeys(str(h["pageid"]) for r in rows for h in r["nearby"]))
    prelim={k:v["page"] for k,v in meta.items() if v.get("complete") and v.get("page")}
    precomplete={k for k,v in meta.items() if v.get("complete")}
    for batch in chunks([k for k in spatial if k not in precomplete],50):
        if api.paused or time.monotonic()>=spatial_deadline:break
        pages,complete=query_all(api,{"action":"query","prop":"categories","cllimit":"max","clshow":"!hidden","pageids":"|".join(batch)},spatial_deadline)
        if not complete:break
        precomplete.update(batch);prelim.update(pages)
    filtered={}
    for r in rows:
        edges={str(e["pageid"]):e for e in r["nearby"]}
        possible=set(direct[r["id"]])|set(cats[r["id"]])|set(edges)
        best=[]
        for k in possible:
            pg=prelim.get(k)
            if not pg or pg.get("ns")!=6 or not photo_name(pg.get("title","")):continue
            cc=[v["title"].removeprefix("Category:") for v in pg.get("categories",[])]
            ev=identity(r,pg["title"],cc,cats[r["id"]].get(k),k in direct[r["id"]],edges.get(k))
            if ev is not None:best.append((ev,k))
        filtered[r["id"]]=[k for ev,k in sorted(best,key=lambda x:(-x[0],int(x[1])))[:20]]
    meta=fetch_metadata(api,list(dict.fromkeys(k for keys in filtered.values() for k in keys)),a.out/"metadata.json",deadline)
    out=[]
    for r in rows:
        es={str(e["pageid"]):e for e in r["nearby"]};cs=[]
        for k in filtered[r["id"]]:
            m=meta.get(k,{})
            if not m.get("complete"):continue
            pg=m.get("page") or {}
            if pg.get("ns")!=6 or not pg.get("imageinfo") or not photo_name(pg.get("title","")):continue
            ii=pg["imageinfo"][0];rights=licence(ii.get("extmetadata",{}))
            if not rights or not rights.get("artist") or min(ii.get("width",0),ii.get("height",0))<400 or ii.get("mime") not in ("image/jpeg","image/png","image/webp") or not ii.get("url") or not ii.get("descriptionurl"):continue
            cc=[v["title"].removeprefix("Category:") for v in pg.get("categories",[])]
            exact=cats[r["id"]].get(k);d=k in direct[r["id"]]
            ev=identity(r,pg["title"],cc,exact,d,es.get(k))
            if ev is None:continue
            cs.append({"pageid":k,"file":pg["title"].removeprefix("File:"),"score":ev,"exact_category":exact,"direct_link":d,"spatial":es.get(k),"page":ii["descriptionurl"],"url":ii["url"],"width":ii["width"],"height":ii["height"],"mime":ii["mime"],"commons_categories":cc,**rights,"status":"candidate_pending_visual_review","rights_review_required":r["type"] in RELIGIOUS or r["type"] in {"fort","monument","tour","pont"}})
        if cs:out.append({**{k:v for k,v in r.items() if k not in ("nearby","direct_files")},"candidates":sorted(cs,key=lambda c:(-c["score"],-min(c["width"],c["height"]),int(c["pageid"])))[:3]})
    save(a.out/"candidats.json",out)
    # One deterministic sample of up to 50 per real family + full remarkable/exceptional selection.
    all_audits={};summaries={}
    for t in sorted({r["type"] for r in rows}):
        pool=sorted([r for r in out if r["type"]==t],key=lambda r:r["id"])
        sample=random.Random("CIMES-V7-"+t+"-20261217").sample(pool,min(50,len(pool)))
        sample_ids={r["id"] for r in sample}
        notable=[r for r in pool if r["rarity"]!="classique"]
        audit=sample+[r for r in notable if r["id"] not in sample_ids]
        selected=[{"numero":i+1,**r,"sondage":r["id"] in sample_ids} for i,r in enumerate(audit)]
        all_audits[t]=selected;summaries[t]={"places":sum(r["type"]==t for r in rows),"candidates":len(pool),"by_rarity":dict(collections.Counter(r["rarity"] for r in pool)),"survey_size":len(sample),"notable_audit":len(notable),"total_audit_unique":len(selected)}
        assert len(selected)==len({r["id"] for r in selected})
    save(a.out/"audit-selections.json",all_audits)
    summary={"group":a.group,"families":summaries,"wikidata":wd,"direct_files":len(allfiles),"direct_titles_processed":direct_titles_processed,"resolved_direct_files":sum(file_key(f) in filename_ids for f in allfiles),"linked_metadata_pending":sum(not meta.get(k,{}).get("complete") for k in linked),"category_total":len({c for r in rows for c in r["categories"]}),"category_completed":sum(v=="complete" for v in cat_status.values()),"category_attempted":len(cat_status),"spatial_pages":len(spatial),"spatial_metadata_completed":sum(k in precomplete for k in spatial),"candidate_metadata_pending":sum(not meta.get(k,{}).get("complete") for k in set(k for v in filtered.values() for k in v)),"commons_errors":api.errors,"commons_calls":api.calls,"elapsed_seconds":round(time.monotonic()-start,1),"candidate_places":len(out),"validated":0,"published":0}
    summary["complete_within_search_bounds"]=not wd["pending"] and summary["direct_titles_processed"]==summary["direct_files"] and not summary["linked_metadata_pending"] and summary["category_attempted"]==summary["category_total"] and all(v=="complete" or (v=="truncated_or_pending" and len(cat_files[c])>=100) for c,v in cat_status.items()) and summary["spatial_metadata_completed"]==len(spatial) and not summary["candidate_metadata_pending"] and not api.errors
    save(a.out/"summary.json",summary);print("NEXT_FAMILY_SEARCH",json.dumps(summary,ensure_ascii=False),flush=True)
    # Partial searches are explicit, not treated as missing photos; retain the usable candidates.
    print("NEXT_FAMILY_STATUS", "COMPLETE_WITHIN_BOUNDS" if summary["complete_within_search_bounds"] else "PARTIAL_SOURCES_RETAINED",flush=True)

def render(a):
    selections=load(a.out/"audit-selections.json")
    reports={}
    # Family-level survey + complete remarkable/exceptional lists; small files,
    # one frozen audit selection, no substitutions or extra experiments.
    for family,selected in selections.items():
        reports[family]={"selected":len(selected),"rendered":0,"batches":[]}
        for start in range(0,len(selected),200):
            batch=selected[start:start+200]
            dest=a.out/"audit"/family/f"lot-{1+start//200:02d}"
            dest.mkdir(parents=True,exist_ok=True)
            save(dest/"audit-selection.json",batch)
            summary={"family":family,"first_number":batch[0]["numero"],"last_number":batch[-1]["numero"],"total_audit_unique":len(batch),"survey_size":sum(r["sondage"] for r in batch),"notable_audit_size":sum(r["rarity"]!="classique" for r in batch),"published":0}
            try:
                review(family,batch,summary,dest)
                reports[family]["rendered"]+=len(batch);reports[family]["batches"].append({"lot":dest.name,"status":"complete","images":len(batch)})
            except AssertionError as e:
                reports[family]["batches"].append({"lot":dest.name,"status":"partial","reason":str(e)})
                save(a.out/"audit-render-summary.json",reports)
                print("AUDIT_RENDER_PARTIAL: preserve exact selections and stop instead of hitting service again",flush=True)
                return
            save(a.out/"audit-render-summary.json",reports)
    save(a.out/"audit-render-summary.json",reports)
    print("AUDIT_RENDER_COMPLETE",json.dumps(reports,ensure_ascii=False),flush=True)

def fixtures():
    assert matches("Dent de Crolles","La Dent de Crolles depuis la vallée.jpg")
    assert not matches("Dent de Crolles","Dent du Chat.jpg")
    assert not matches("Le Grand Mont","Le Grand Mont.jpg"),"generic ambiguous name"
    r={"name":"Dent de Crolles","type":"sommet","radius_m":10000}
    assert identity(r,"Dent de Crolles depuis la vallée.jpg",[],None,False,{"distance_m":8000,"coordinate_type":"camera"}) is not None
    assert identity(r,"Grenoble vallée.jpg",[],None,True,None) is None
    assert identity(r,"Dent de Crolles.jpg",[],None,False,{"distance_m":12000,"coordinate_type":"camera"}) is None
    assert bad_title("eglise","Église Saint Martin chœur.jpg") and bad_title("eglise","Église Saint Martin intérieur.jpg")
    assert not bad_title("sommet","Dent de Crolles depuis la vallée.jpg")
    assert direct_file("http://commons.wikimedia.org/wiki/Special:FilePath/Photo%20test.jpg")=="Photo test.jpg"
    assert direct_file("https://example.com/image.jpg") is None
    assert bad_title("reserve","Périmètre RNR exemple.png")
    assert bad_title("sommet","Vue depuis le sommet.jpg")
    assert bad_title("eglise","Autel de Saint Martin.jpg")
    assert identity(r,"Dent du Chat.jpg",["Dent de Crolles"],"Dent de Crolles",False,None) is None
    print("NEXT_FAMILIES_FIXTURES_OK",flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument("mode",choices=("plan","search","render","test"))
    for x in ("catalogue","registry","osm","index","approved","plan","out"):p.add_argument("--"+x,type=pathlib.Path)
    p.add_argument("--group",choices=GROUPS);p.add_argument("--minutes",type=int,default=80)
    a=p.parse_args();fixtures()
    closure=pathlib.Path(__file__).resolve().parents[1]/"data/photo-audit/v7-decisions.json"
    if a.mode in ("plan","search") and closure.exists() and load(closure).get("status")=="closed_no_more_passes":
        p.error("V7 closed: no general search; manual review only")
    if a.mode=="plan":plan(a)
    if a.mode=="search":search(a)
    if a.mode=="render":render(a)
if __name__=="__main__":main()
