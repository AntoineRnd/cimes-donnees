"""Independent DATAtourisme source audit, not a publication step.
Two conservative passes, exact and explicit name normalization. Retain all
prior leads and source ownership; no copied prose, no app/CW5 or rarity writes.
"""
import argparse,collections,csv,datetime,hashlib,json,pathlib,re,urllib.request
from photo_priority_audit import read,load_registry,catalogue,canonicalize
from story_merimee_enrichment import norm,point,distance,distinct,REGISTRY
from story_merimee_variants import key
DATASET="https://www.data.gouv.fr/api/1/datasets/datatourisme-la-plateforme-nationale-des-donnees-touristiques/"
APP_COMMIT="48b265125b471d330b34a439a23268831c3d8f6d"
TYPES={
"eglise":{"Church","Cathedral","Basilica"},"chapelle":{"Chapel"},"chateau":{"Castle"},
"abbaye":{"Abbey"},"cathedrale":{"Cathedral"},"fort":{"Fort"},"musee":{"Museum"},
"monument":{"HistoricMonument","Monument","RemarkableBuilding"},"pont":{"Bridge"},
"manoir":{"Manor"},"phare":{"Lighthouse"},"moulin":{"Mill"},"lavoir":{"WashHouse"},
"fontaine":{"Fountain"},"calvaire":{"Calvary"},"croix":{"Calvary"},"synagogue":{"Synagogue"},
"mosquee":{"Mosque"},"temple":{"Temple"},"memorial":{"Memorial"},"tour":{"Tower"},
"ruines":{"Ruins","ArcheologicalSite","ArchaeologicalSite"},"hotel_particulier":{"RemarkableBuilding"},
"sculpture":{"Sculpture","Statue"},"art_urbain":{"StreetArt"}}
FIELDS={"name":("nom_du_poi","label","name"),"types":("categories_de_poi","type","types"),
"lat":("latitude",),"lon":("longitude",),"description":("description",),
"producer":("createur_de_la_donnee","creator","producer","hasbeencreatedby"),
"updated":("date_de_mise_a_jour","lastupdate","last_update","lastupdatedate"),
"sourceId":("uri_id_du_poi","uri","id")}
def uri(s):
    s=str(s or "").strip()
    if not re.fullmatch(r"https?://data\.datatourisme\.fr/[^\s?#]+",s):return None
    return "https://"+s.split("://",1)[1]
def existing_sources():
    out={}
    for n in (1,2,3):
        data=read(pathlib.Path(f"scripts/story_datatourisme_sources_{n}.json"))
        if data["source_commit"]!=APP_COMMIT:raise ValueError("Wrong pinned overlay source")
        for i,s in data["sources"].items():
            u=uri(s)
            if not u or (i in out and out[i]!=u):raise ValueError("Conflicting existing URI "+i)
            out[i]=u
    index=read(pathlib.Path("scripts/story_datatourisme_index.json"))
    if not set(index["ids"])<=set(out):raise ValueError("Incomplete existing source ownership")
    return out
def check_license(dataset):
    # The official DATAtourisme dataset declares Open Licence 2.0 in
    # its description; the API currently exposes the legacy fr-lo code.
    code=dataset.get("license")
    if code not in {"lov2","etalab-2.0","fr-lo"}:raise ValueError("Unexpected license "+str(code))
    return code

def download(path):
    def get(url):return urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"CIMES-heritage-source-audit/1.0"}),timeout=120)
    with get(DATASET) as f:d=json.load(f)
    license_code=check_license(d)
    matches=[r for r in d["resources"] if str(r.get("format","")).lower()=="csv" and re.fullmatch(r"datatourisme[-_.]places?(?:[-_.]csv)?",str(r.get("title","")).strip(),re.I)]
    if len(matches)!=1:raise ValueError("National PLACE resource not unique")
    r=matches[0];url=r["url"]
    if not url.startswith("https://"):raise ValueError("HTTPS required")
    h=hashlib.sha256();size=0
    with get(url) as f,path.open("wb") as target:
        while chunk:=f.read(1024*1024):
            size+=len(chunk)
            if size>1000*1024*1024:raise ValueError("Source exceeds audit limit")
            h.update(chunk);target.write(chunk)
    return {"dataset":DATASET,"resource_id":r["id"],"url":url,"sha256":h.hexdigest(),"bytes":size,"license":"Licence Ouverte 2.0","license_code":license_code,"license_evidence":"https://www.datatourisme.fr/faq/","last_modified":r.get("last_modified")}
def schema(headers):
    cols={norm(k).replace(" ","_"):k for k in headers}
    mapping={k:next((cols[a] for a in aliases if a in cols),None) for k,aliases in FIELDS.items()}
    if None in mapping.values():raise ValueError("Unknown schema "+repr(headers)[:1000])
    return mapping
def rows(path):
    csv.field_size_limit(16*1024*1024)
    with path.open(encoding="utf-8-sig",newline="") as stream:
        matches=[]
        for sep in (",",";","\t"):
            stream.seek(0)
            try:
                headers=next(csv.reader(stream,delimiter=sep,strict=True))
                mapping=schema(headers);matches.append((sep,mapping))
            except (ValueError,csv.Error,StopIteration):pass
        if len(matches)!=1:raise ValueError("National PLACE header schema not unique")
        sep,mapping=matches[0];stream.seek(0)
        print("DATATOURISME_SCHEMA",repr(sep),mapping,flush=True)
        for row in csv.DictReader(stream,delimiter=sep):
            if None in row or any(row.get(v) is None for v in mapping.values()):raise ValueError("Malformed source record")
            yield {k:(row.get(v) or "").strip() for k,v in mapping.items()}
def valid(r):
    try:d=datetime.date.fromisoformat(r["updated"][:10])
    except ValueError:return False
    return bool(uri(r["sourceId"]) and r["producer"] and 60<=len(r["description"])<=5000 and d<=datetime.date.today() and not re.search(r"<[^>]+>",r["description"]))
def variants(name):
    if not distinct(name):return set()
    out={key(name)}
    m=re.fullmatch(r"(.+?)\s*\(([^()]+)\)\s*",name)
    if m and distinct(m[1]):out.add(key(m[1]))
    # No generic substring, fuzzy name or removal of geographic qualifiers.
    return out
def category(p,r):
    c=p.get("t2") if p.get("t2") in TYPES else p.get("c")
    types={re.split(r"[/#:]",s.strip())[-1] for s in r["types"].split("|") if s.strip()}
    return bool(TYPES.get(c,set())&types)
def match(places,targets,records,owned):
    idx=collections.defaultdict(list);alt=collections.defaultdict(list)
    for i,p in places.items():
        name=p.get("n")
        if p.get("ret") or not distinct(name) or not point(p.get("lat"),p.get("lon")):continue
        idx[norm(name)].append((i,p))
        for k in variants(name):alt[k].append((i,p))
    proposed=collections.defaultdict(dict);owners=collections.defaultdict(set);counts=collections.Counter()
    for r in records:
        counts["rows"]+=1
        pos=point(r["lat"],r["lon"]);u=uri(r["sourceId"])
        if not pos or not u or not valid(r):counts["invalid_metadata"]+=1;continue
        if not distinct(r["name"]):continue
        near={}
        for i,p in idx.get(norm(r["name"]),[]):
            d=distance(pos,point(p["lat"],p["lon"]))
            if d<=100:near[i]=(p,d,"exact")
        # Always include close variant competitors, even if exact name matched.
        for k in variants(r["name"]):
            for i,p in alt.get(k,[]):
                d=distance(pos,point(p["lat"],p["lon"]))
                if d<=75 and i not in near:near[i]=(p,d,"normalized_variant")
        if len(near)!=1:
            if near:counts["ambiguous_place"]+=1
            continue
        i,(p,d,rule)=next(iter(near.items()))
        if not category(p,r):counts["type_mismatch"]+=1;continue
        owners[u].add(i)
        if i not in targets or u in owned:continue
        rec={"id":i,"name":p["n"],"category":p.get("c"),"source":"DATAtourisme","producer":r["producer"],
             "sourceId":u,"updated":r["updated"][:10],"license":"Licence Ouverte 2.0","distance_m":round(d,1),
             "match_rule":rule,"description_chars":len(r["description"]),
             "description_sha256":hashlib.sha256(r["description"].encode("utf-8")).hexdigest(),
             "status":"source_candidate_not_published"}
        prior=proposed[i].get(u)
        if prior is not None and prior!=rec:proposed[i]["conflict"]=None
        proposed[i][u]=rec
    out={}
    for i,choices in proposed.items():
        if len(choices)!=1 or "conflict" in choices:counts["ambiguous_source"]+=1;continue
        u,r=next(iter(choices.items()))
        if len(owners[u])!=1:counts["shared_source"]+=1;continue
        out[i]=r
    counts["matched"]=len(out)
    return out,dict(counts)
def main():
    a=argparse.ArgumentParser()
    for x in ("atlas-root","coverage","baseline","variants","output","csv"):a.add_argument("--"+x,type=pathlib.Path,required=True)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    for path in (args.coverage,args.baseline,args.variants):
        if read(path/"summary.json")["registry_sha256"]!=REGISTRY:raise ValueError("Wrong frozen registry")
    queue=read(args.coverage/"missing-material.json");byid={r["id"]:r for r in queue}
    prior=read(args.baseline/"known-leads.json")+read(args.baseline/"new-merimee-leads.json")+read(args.variants/"additional-merimee-leads.json")
    excluded={r["id"] for r in prior}
    if len(queue)!=40411 or len(byid)!=40411 or len(prior)!=1106 or len(excluded)!=1106 or not excluded<=set(byid):raise ValueError("Baseline mismatch")
    _,aliases,overrides,_=load_registry(args.atlas_root)
    raw,regions,conflicts=catalogue(args.atlas_root/"enrichi")
    if conflicts:raise ValueError("Conflicting catalogue")
    places={i:p for i,p,_,_ in canonicalize(raw,regions,aliases,overrides,True)}
    existing=existing_sources()
    targets=set(byid)-excluded-{aliases.get(i,i) for i in existing}
    source=download(args.csv)
    out,counts=match(places,targets,rows(args.csv),set(existing.values()))
    if counts.get("rows",0)<10000 or set(out)&excluded:raise ValueError("Incomplete national scan or duplicate")
    for i,r in out.items():r["rarity"]=byid[i]["rarity"]
    report={"registry_sha256":REGISTRY,"source":source,"baseline_count":1106,"existing_overlay_source_ids":len(existing),
            "new_candidates":len(out),"combined_candidates":1106+len(out),"new_by_rarity":dict(collections.Counter(r["rarity"] for r in out.values())),
            "match_rules":dict(collections.Counter(r["match_rule"] for r in out.values())),"matching":counts,"approved_texts":0,
            "note":"Source references and metadata only. Tourism description presence is not proof of historical interest. No existing descriptions overwritten."}
    for name,obj in (("summary",report),("additional-datatourisme-leads",list(out.values()))):
        (args.output/(name+".json")).write_text(json.dumps(obj,ensure_ascii=False,indent=2))
    print("STORY_DATATOURISME",json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
