"""Small French Wikipedia identity pilot for missing material heritage.
Single sequential geosearch requests, bounded budget, no retries on rate
limits, no copying article prose, no publication or catalogue changes.
"""
import argparse,collections,datetime,hashlib,json,pathlib,re,time,urllib.parse,urllib.request,urllib.error
from photo_priority_audit import read,load_registry,catalogue,canonicalize
from story_merimee_enrichment import distinct,point,distance,REGISTRY
from story_merimee_variants import key
API="https://fr.wikipedia.org/w/api.php"
UA="CIMES-story-source-pilot/1.0 (https://github.com/AntoineRnd/cimes-donnees)"
LIMIT=60
# Explicit category-name signals. Unknown categories remain outside this pilot.
PREFIX={"eglise":{"eglise","cathedrale","basilique","abbatiale"},"chapelle":{"chapelle"},"chateau":{"chateau","donjon"},
"fort":{"fort","citadelle"},"musee":{"musee"},"phare":{"phare"},"moulin":{"moulin"},"pont":{"pont","viaduc"},
"fontaine":{"fontaine"},"lavoir":{"lavoir"},"manoir":{"manoir"},"synagogue":{"synagogue"},"mosquee":{"mosquee"},
"temple":{"temple"},"tour":{"tour"},"calvaire":{"calvaire"},"croix":{"croix"},"abbaye":{"abbaye"},
"cathedrale":{"cathedrale"},"hotel_particulier":{"hotel"},"porte":{"porte"}}
def category(p):
    return p.get("subtype") if p.get("subtype") in PREFIX else p.get("category")
def names(title):
    out={key(title)}
    m=re.fullmatch(r"(.+?)\s*\([^()]+\)\s*",title)
    if m:out.add(key(m[1]))
    return out
def qualified(p):
    n=p.get("name") or ""
    return distinct(n) and category(p) in PREFIX and key(n).split()[0] in PREFIX[category(p)] and bool(point(p.get("lat"),p.get("lon")))
def panel(rows,excluded):
    # Deterministic round-robin across categories and rarities, rather than
    # taking the first 60 national IDs. Not a representative coverage estimate.
    groups=collections.defaultdict(list)
    for p in rows:
        if p["id"] in excluded or p.get("identity_rejected") or not qualified(p):continue
        groups[(p["rarity"],category(p))].append(p)
    for group in groups.values():
        group.sort(key=lambda p:hashlib.sha256(p["id"].encode()).hexdigest())
    order=sorted(groups,key=lambda g:(g[0]!="remarquable",g[1]))
    result=[]
    while len(result)<LIMIT and any(groups.values()):
        for g in order:
            if groups[g]:result.append(groups[g].pop(0))
            if len(result)==LIMIT:break
    return result
def inspect(p,pages,owners):
    out=[]
    for page in pages:
        title=page.get("title","");props=page.get("pageprops",{})
        qid=props.get("wikibase_item")
        if page.get("ns")!=0 or "disambiguation" in props or not re.fullmatch(r"Q\d+",str(qid)):continue
        if key(p["name"]) not in names(title):continue
        if key(title).split()[0] not in PREFIX.get(category(p),set()):continue
        coords=[x for x in page.get("coordinates",[]) if x.get("primary") is not None and x.get("globe","earth")=="earth"]
        if len(coords)!=1:continue
        pos=point(coords[0].get("lat"),coords[0].get("lon"))
        if not pos:continue
        d=distance(pos,point(p["lat"],p["lon"]))
        if d>75 or owners.get(qid,set())-{p["id"]}:continue
        url=page.get("fullurl","")
        if not url.startswith("https://fr.wikipedia.org/wiki/"):continue
        if not isinstance(page.get("pageid"),int) or not isinstance(page.get("lastrevid"),int):continue
        out.append({"id":p["id"],"name":p["name"],"rarity":p["rarity"],"category":category(p),"qid":qid,
                    "article_title":title,"article_url":url,"pageid":page["pageid"],"revision":page["lastrevid"],
                    "distance_m":round(d,1),"match_rule":"exact_normalized_name_and_primary_coordinate",
                    "status":"source_candidate_not_published"})
    return out[0] if len(out)==1 else None
def lookup(p):
    args={"action":"query","generator":"geosearch","ggscoord":f'{p["lat"]}|{p["lon"]}',"ggsradius":100,
          "ggslimit":50,"ggsnamespace":0,"prop":"coordinates|pageprops|info","inprop":"url","coprimary":"primary",
          "format":"json","formatversion":2,"maxlag":5}
    req=urllib.request.Request(API+"?"+urllib.parse.urlencode(args),headers={"User-Agent":UA,"Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=20) as f:d=json.load(f)
    if "error" in d:raise RuntimeError("API error: "+str(d["error"].get("code")))
    if "continue" in d:return [] # incomplete search cannot prove uniqueness
    return d.get("query",{}).get("pages",[])
def main():
    a=argparse.ArgumentParser()
    for x in ("atlas-root","coverage","baseline","variants","datatourisme","output"):a.add_argument("--"+x,type=pathlib.Path,required=True)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    for path in (args.coverage,args.baseline,args.variants,args.datatourisme):
        if read(path/"summary.json")["registry_sha256"]!=REGISTRY:raise ValueError("Wrong registry")
    queue=read(args.coverage/"missing-material.json")
    prior=read(args.baseline/"known-leads.json")+read(args.baseline/"new-merimee-leads.json")+read(args.variants/"additional-merimee-leads.json")+read(args.datatourisme/"additional-datatourisme-leads.json")
    excluded={r["id"] for r in prior}
    if len(queue)!=40411 or len(prior)!=1143 or len(excluded)!=1143 or not excluded<={r["id"] for r in queue}:raise ValueError("Wrong baseline")
    _,aliases,overrides,_=load_registry(args.atlas_root)
    raw,regions,conflicts=catalogue(args.atlas_root/"enrichi")
    if conflicts:raise ValueError("Conflicting catalogue")
    owners=collections.defaultdict(set)
    for i,p,ids,_ in canonicalize(raw,regions,aliases,overrides,True):
        for q in [p.get("wd")]+[raw[x].get("wd") for x in ids]:
            if isinstance(q,str) and re.fullmatch(r"Q\d+",q):owners[q].add(i)
    selected=panel(queue,excluded)
    (args.output/"panel.json").write_text(json.dumps(selected,ensure_ascii=False,indent=2))
    hits=[];done=[];errors=[];blocked=False
    for p in selected:
        try:
            pages=lookup(p)
            h=inspect(p,pages,owners)
            if h:hits.append(h)
            done.append(p["id"])
        except (OSError,ValueError,RuntimeError) as e:
            errors.append({"id":p["id"],"error":str(e)[:200]})
            # Stop on the first failure; never retry/ramp traffic.
            blocked=True;break
        time.sleep(1.2)
    counts=collections.Counter(h["qid"] for h in hits)
    accepted=[h for h in hits if counts[h["qid"]]==1]
    report={"registry_sha256":REGISTRY,"baseline_count":1143,"panel_size":len(selected),"completed_queries":len(done),
            "new_candidates":len(accepted),"combined_candidates":1143+len(accepted),"new_by_rarity":dict(collections.Counter(h["rarity"] for h in accepted)),
            "errors":errors,"status":"partial_api_blocked" if blocked else "pilot_complete","approved_texts":0,
            "note":"Small non-representative pilot. Exact name, category prefix, primary coordinates <=75 m and unique QID; identity candidates only, no article prose or live integration."}
    for name,obj in (("summary",report),("additional-wikipedia-leads",accepted)):
        (args.output/(name+".json")).write_text(json.dumps(obj,ensure_ascii=False,indent=2))
    print("STORY_WIKIPEDIA",json.dumps(report,ensure_ascii=False),flush=True)
    if blocked:raise SystemExit(2)
if __name__=="__main__":main()
