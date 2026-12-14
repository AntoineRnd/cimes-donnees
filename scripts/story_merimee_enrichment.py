"""Discover additional source references for missing material heritage.
Reuse known leads first, then match the official Mérimée CSV offline.
No copied notices, no automatic publication, no rarity or catalogue writes.
"""
import argparse,collections,csv,hashlib,json,math,pathlib,re,unicodedata,urllib.request
from photo_priority_audit import read,load_registry,catalogue,canonicalize,digest
from story_coverage_audit import story_scope
DATASET="https://www.data.gouv.fr/api/1/datasets/immeubles-proteges-au-titre-des-monuments-historiques-2/"
RESOURCE="3a52af4a-f9da-4dcc-8110-b07774dfb3bc"
REGISTRY="6ac6fb55395d3ad23cd529bc448fe12dfcec8fdd34c1a7e431c67b8f45ab2db4"
GENERIC={"eglise","chapelle","chateau","fort","moulin","pont","monument","maison","hotel","fontaine","croix","calvaire","lavoir","tour","porte","ruines","vestiges","musee","manoir","phare","sculpture","mosquee","synagogue","temple","oratoire","memorial","statue","petit patrimoine"}
TYPES={
"eglise":{"eglise","cathedrale","basilique","abbatiale","prieure","abbaye"},
"chapelle":{"chapelle"},"chateau":{"chateau","donjon"},"fort":{"fort","fortification","citadelle","redoute"},
"manoir":{"manoir"},"hotel_particulier":{"hotel"},"moulin":{"moulin"},"phare":{"phare"},
"pont":{"pont","viaduc"},"fontaine":{"fontaine"},"lavoir":{"lavoir"},"calvaire":{"calvaire","croix"},"croix":{"croix","calvaire"},
"tour":{"tour"},"porte":{"porte"},"musee":{"musee"},"mosquee":{"mosquee"},"synagogue":{"synagogue"},"temple":{"temple"},
"oratoire":{"oratoire"},"sculpture":{"statue","sculpture"},"art_urbain":{"fresque","sculpture"},"memorial":{"memorial","monument"},
"ruines":{"ruines","vestiges"},"monument":{"monument","statue","obelisque","arc"}}
def norm(s):
    # Remove combining accents, but keep punctuation as token boundaries.
    # Dropping non-ASCII first joins l’édifice into ledifice.
    n=unicodedata.normalize("NFKD",str(s or "").casefold()).replace("œ","oe").replace("æ","ae")
    n="".join(ch for ch in n if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^a-z0-9]+"," ",n).split())
def distinct(s):
    n=norm(s)
    return n not in GENERIC and len(n)>=7 and len(n.split())>=2
def point(lat,lon):
    try:
        a,b=float(lat),float(lon)
        if math.isfinite(a) and math.isfinite(b) and 41<=a<=52 and -6<=b<=10:return a,b
    except (ValueError,TypeError):pass
    return None
def parse_point(s):
    try:
        a,b=re.split(r"\s*[,;]\s*",s.strip())
        return point(a,b)
    except ValueError:return None
def distance(a,b):
    return 6371000*math.hypot(math.radians(a[0]-b[0]),math.radians(a[1]-b[1])*math.cos(math.radians((a[0]+b[0])/2)))
def fields(headers):
    columns={norm(h):h for h in headers if h}
    aliases={"ref":("reference","ref"),"title":("titre editorial de la notice","titre editorial","tico","titre"),
             "deno":("denomination de l edifice","deno","denomination"),"other":("autre appellation de l edifice","appel"),
             "coords":("coordonnees au format wgs84","coordonnees wgs84","coordonnees","geolocalisation","geo point 2d","coord","geoloc","coordonnees au format wgs 84"),
             "history":("historique","hist"),"century":("siecle de la campagne principale de construction","scle","siecle de construction"),
             "commune":("commune forme editoriale","commune forme index","commune","wcom","com"),
             "updated":("date de la derniere mise a jour","dmaj")}
    result={k:next((columns[x] for x in v if x in columns),None) for k,v in aliases.items()}
    for k in ("ref","title","deno","coords","history"):
        if result[k] is None:raise ValueError("Missing Mérimée field "+k+"; columns="+repr(headers)[:3500])
    return result
def download(path):
    def get(url):return urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"CIMES-heritage-source-audit/1.0"}),timeout=120)
    with get(DATASET) as f:d=json.load(f)
    if d.get("organization",{}).get("id")!="534fff91a3a7292c64a77f73":raise ValueError("Unexpected publisher")
    if d.get("license")!="lov2":raise ValueError("Unexpected source license: "+str(d.get("license")))
    r=[r for r in d["resources"] if r["id"]==RESOURCE and str(r.get("format","")).lower()=="csv"]
    if len(r)!=1:raise ValueError("Expected official CSV resource")
    r=r[0];url=r.get("extras",{}).get("analysis:parsing:parquet_url")
    if not isinstance(url,str) or not url.startswith("https://hydra.s3.rbx.io.cloud.ovh.net/parquet/") or not url.endswith("/"+RESOURCE+".parquet"):raise ValueError("No verified structured export for resource")
    if not url.startswith("https://"):raise ValueError("HTTPS required")
    h=hashlib.sha256();size=0
    with get(url) as f,path.open("wb") as target:
        while chunk:=f.read(1024*1024):
            size+=len(chunk)
            if size>250*1024*1024:raise ValueError("Unexpectedly large CSV")
            h.update(chunk);target.write(chunk)
    with path.open("rb") as f:
        if f.read(4)!=b"PAR1":raise ValueError("Downloaded file is not Parquet")
        f.seek(-4,2)
        if f.read(4)!=b"PAR1":raise ValueError("Incomplete Parquet file")
    return {"dataset":DATASET,"resource_id":RESOURCE,"resource_url":url,"format":"parquet","original_resource_url":r["url"],"sha256":h.hexdigest(),"bytes":size,"license":"Licence Ouverte 2.0","publisher":"Ministère de la Culture","last_modified":r.get("last_modified")}
def detect_schema(stream):
    # CSV notices contain long, quoted multiline historical texts. Sniffer
    # fails on truncated samples; only the header is needed for detection.
    matches=[];errors=[]
    for sep in (";",",","\t"):
        stream.seek(0)
        try:
            headers=next(csv.reader(stream,delimiter=sep,strict=True))
            if len(headers)<5:continue
            mapping=fields(headers)
            matches.append((sep,mapping))
        except (csv.Error,StopIteration,ValueError) as e:
            errors.append((repr(sep),str(e)[:3500]))
    stream.seek(0)
    if len(matches)!=1:raise ValueError("CSV schema not uniquely recognized: "+repr(errors))
    return matches[0]
def rows(path):
    csv.field_size_limit(8*1024*1024)
    with path.open(encoding="utf-8-sig",newline="") as f:
        sep,mapping=detect_schema(f)
        reader=csv.DictReader(f,delimiter=sep,strict=True)
        print("MERIMEE_SCHEMA",repr(sep),mapping,flush=True)
        for row in reader:
            if None in row or any(row.get(v) is None for v in mapping.values() if v):
                raise ValueError("Malformed CSV row at line "+str(reader.line_num))
            yield {k:(row.get(v) or "").strip() if v else "" for k,v in mapping.items()}
def structured_value(value):
    if value is None:return ""
    if isinstance(value,(list,tuple)):return " ; ".join(structured_value(v) for v in value)
    if isinstance(value,dict):
        if "lat" in value and "lon" in value:return str(value["lat"])+","+str(value["lon"])
        return json.dumps(value,ensure_ascii=False)
    return str(value).strip()
def parquet_rows(path):
    import pyarrow.parquet as pq
    parquet=pq.ParquetFile(path)
    headers=parquet.schema_arrow.names
    print("MERIMEE_PARQUET_HEADERS",headers,flush=True)
    mapping=fields(headers)
    print("MERIMEE_SCHEMA",mapping,"rows",parquet.metadata.num_rows,flush=True)
    if not 20000<=parquet.metadata.num_rows<=100000:raise ValueError("Unexpected national row count")
    for batch in parquet.iter_batches(batch_size=2048,columns=sorted({v for v in mapping.values() if v})):
        for row in batch.to_pylist():
            yield {k:structured_value(row.get(v)) if v else "" for k,v in mapping.items()}
def compatible(p,r):
    cat=p.get("t2") if p.get("t2") in TYPES else p.get("c")
    words=set(norm(r["deno"]).split())
    return bool(TYPES.get(cat,set())&words)
def period(value):
    # Only unambiguous single Roman/Arabic century values, no inferred year.
    n=norm(value)
    m=re.fullmatch(r"([ivxlcdm]+|[0-9]{1,2})\s*(?:e|eme|er)?\s*siecle",n)
    if not m:return None
    token=m[1].upper()
    if token.isdigit():
        number=int(token)
        roman=["I","II","III","IV","V","VI","VII","VIII","IX","X","XI","XII","XIII","XIV","XV","XVI","XVII","XVIII","XIX","XX","XXI"]
        if not 1<=number<=21:return None
        token=roman[number-1]
    if token not in {"I","II","III","IV","V","VI","VII","VIII","IX","X","XI","XII","XIII","XIV","XV","XVI","XVII","XVIII","XIX","XX","XXI"}:return None
    return token+("er" if token=="I" else "e")+" siècle"
def match(places,targets,records):
    index=collections.defaultdict(list);counts=collections.Counter();proposed=collections.defaultdict(dict)
    # Include all canonical places, even existing descriptions, when checking identity ambiguity.
    for i,p in places.items():
        name=p.get("n")
        if distinct(name) and point(p.get("lat"),p.get("lon")):index[norm(name)].append((i,p))
    for r in records:
        counts["rows"]+=1
        ref=r["ref"]
        if not re.fullmatch(r"PA[0-9A-Z]{8}",ref):continue
        pos=parse_point(r["coords"])
        if not pos:counts["unusable_coordinates"]+=1;continue
        names={norm(r[k]) for k in ("title","other") if distinct(r[k])}
        near={}
        for name in names:
            for i,p in index.get(name,[]):
                d=distance(pos,point(p["lat"],p["lon"]))
                if d<=100:near[i]=(p,d)
        if not near:continue
        if len(near)!=1:counts["ambiguous_place"]+=1;continue
        i,(p,d)=next(iter(near.items()))
        if i not in targets:continue
        if not compatible(p,r):counts["type_mismatch"]+=1;continue
        if len(r["history"])<60 and not period(r["century"]):counts["no_historical_material"]+=1;continue
        century=period(r["century"])
        record={"id":i,"name":p["n"],"category":p.get("c"),"reference":ref,"source_url":"https://pop.culture.gouv.fr/notice/merimee/"+ref,
                "source":"Ministère de la Culture · Mérimée","license":"Licence Ouverte 2.0","notice_updated":r["updated"],"distance_m":round(d,1),
                "history_available":len(r["history"])>=60,"historical_text_chars":len(r["history"]),"construction_century":century,
                "factual_draft":("La notice Mérimée situe la principale campagne de construction de cet édifice au "+century+".") if century else None,
                "status":"source_candidate_not_published"}
        prior=proposed[i].get(ref)
        if prior is not None and prior!=record:proposed[i]["conflict"]=None
        proposed[i][ref]=record
    refs=collections.Counter(ref for choices in proposed.values() for ref in choices if ref!="conflict")
    out={}
    for i,choices in proposed.items():
        if len(choices)!=1 or "conflict" in choices:counts["ambiguous_notice"]+=1;continue
        ref,record=next(iter(choices.items()))
        if refs[ref]!=1:counts["shared_notice"]+=1;continue
        out[i]=record
    counts["matched"]=len(out)
    return out,dict(counts)
def main():
    a=argparse.ArgumentParser()
    for arg in ("atlas-root","coverage","output","csv"):a.add_argument("--"+arg,type=pathlib.Path,required=True)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    summary=read(args.coverage/"summary.json")
    if summary["registry_sha256"]!=REGISTRY:raise ValueError("Wrong registry")
    queue=read(args.coverage/"missing-material.json")
    if len(queue)!=40411 or len({r["id"] for r in queue})!=40411:raise ValueError("Wrong coverage queue")
    byid={r["id"]:r for r in queue}
    known={i:{"id":i,"rarity":r["rarity"],"name":r["name"],"qid":r["qid"],"frwiki":r["frwiki_verified_snapshot"],"other_wikipedia":r["other_wikipedia_snapshot"],"datatourisme_ids":r["datatourisme_index_ids"]} for i,r in byid.items() if r["frwiki_verified_snapshot"] or r["other_wikipedia_snapshot"] or r["datatourisme_index_present"]}
    if len(known)!=962:raise ValueError("Unexpected prior source count")
    (args.output/"known-leads.json").write_text(json.dumps(list(known.values()),ensure_ascii=False))
    levels,aliases,overrides,_=load_registry(args.atlas_root)
    raw,regions,conflicts=catalogue(args.atlas_root/"enrichi")
    if conflicts:raise ValueError("Catalogue conflicts")
    places={i:p for i,p,_,_ in canonicalize(raw,regions,aliases,overrides,True)}
    targets=set(byid)-set(known)
    if not set(byid)<=set(places):raise ValueError("Missing place")
    source=download(args.csv)
    matched,counts=match(places,targets,parquet_rows(args.csv))
    if not counts.get('rows'):raise ValueError('No rows read from official structured export')
    for i,r in matched.items():r["rarity"]=byid[i]["rarity"]
    report={"registry_sha256":REGISTRY,"source":source,"existing_source_leads":dict(collections.Counter(r["rarity"] for r in known.values())),
            "new_merimee_leads":dict(collections.Counter(r["rarity"] for r in matched.values())),
            "factual_drafts":sum(bool(r["factual_draft"]) for r in matched.values()),"matching":counts,"approved_texts":0,
            "note":"Exact non-generic name, compatible denomination, unique match within 100 m; source candidates only, no copied history, no change to existing stories or tiers."}
    for name,obj in (("summary",report),("new-merimee-leads",list(matched.values()))):
        (args.output/(name+".json")).write_text(json.dumps(obj,ensure_ascii=False,indent=2))
    print("STORY_ENRICHMENT",json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
