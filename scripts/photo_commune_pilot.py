"""Read-only commune card photo coverage pilot. Reproduce the app's P374/P18
selection and Commons licence gate; do not download photos or change CW5,
the app, existing photo choices, territorial identity, or rarity.
"""
import argparse,collections,hashlib,html,json,pathlib,re,time,urllib.parse,urllib.request
GEO="https://geo.api.gouv.fr/communes?fields=code,nom,population&format=json"
SPARQL="https://query.wikidata.org/sparql"
COMMONS="https://commons.wikimedia.org/w/api.php"
UA="CIMES-commune-photo-audit/1.0 (https://github.com/AntoineRnd/cimes-donnees)"
CODE=re.compile(r"^(?:[0-9]{5}|2[AB][0-9]{3})$")
LICENCE=re.compile(r"^(?:CC BY(?:-SA)? (?:1\.0|2\.0|2\.5|3\.0|4\.0)|CC0(?: 1\.0)?|Public domain|Domaine public)$",re.I)
BANDS=(("moins_de_500",0,500),("500_a_1999",500,2000),("2000_a_9999",2000,10000),("10000_et_plus",10000,float("inf")))
SAMPLE_PER_BAND=12
def get(url,params=None):
    if params:url+="?"+urllib.parse.urlencode(params)
    req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=45) as f:
        data=f.read(25_000_001)
    if len(data)>25_000_000:raise ValueError("Response exceeds pilot limit")
    obj=json.loads(data)
    if isinstance(obj,dict) and obj.get("error"):raise RuntimeError("API error: "+str(obj["error"].get("code")))
    return obj,hashlib.sha256(data).hexdigest()
def municipalities(rows):
    bycode={}
    for r in rows:
        code=r.get("code")
        if not isinstance(code,str) or not CODE.fullmatch(code) or code.startswith(("97","98","99")):continue
        if code in bycode:raise ValueError("Duplicate official INSEE code")
        if not isinstance(r.get("nom"),str) or not r["nom"]:raise ValueError("Missing official name")
        pop=r.get("population")
        if type(pop)!=int or pop<0:raise ValueError("Invalid population")
        bycode[code]={"code":code,"name":r["nom"],"population":pop}
    return bycode
def panel(bycode,per_band=SAMPLE_PER_BAND,skip=0):
    result=[];totals={}
    for name,lo,hi in BANDS:
        eligible=[r for r in bycode.values() if lo<=r["population"]<hi]
        totals[name]=len(eligible)
        eligible.sort(key=lambda r:hashlib.sha256(("CIMES-commune-v1-"+r["code"]).encode()).hexdigest())
        result.extend(dict(r,band=name) for r in eligible[skip:skip+per_band])
    return result,totals
def file_key(url):
    try:
        u=urllib.parse.urlsplit(url)
        prefix="/wiki/Special:FilePath/"
        if u.scheme not in ("http","https") or u.hostname!="commons.wikimedia.org" or not u.path.startswith(prefix):return None
        name=urllib.parse.unquote(u.path[len(prefix):]).replace("_"," ").strip()
        if not name or len(name)>240 or re.search(r"[\x00-\x1f|]",name):return None
        return name
    except (ValueError,TypeError):return None
def candidates(code,rows):
    # Same uniqueness gate and deterministic lexical ordering as the app.
    selected=[r for r in rows if r.get("code",{}).get("value")==code]
    items={r.get("item",{}).get("value") for r in selected}
    if not selected:return "no_p18",[]
    if len(items)!=1 or not all(isinstance(i,str) and re.fullmatch(r"https?://www\.wikidata\.org/entity/Q\d+",i) for i in items):return "ambiguous_identity",[]
    out=[]
    for r in sorted(selected,key=lambda r:r.get("image",{}).get("value",""))[:3]:
        name=file_key(r.get("image",{}).get("value"))
        if name and name not in out:out.append(name)
    return ("p18_candidate" if out else "invalid_file_reference"),out
def wikidata(codes):
    if not codes or len(codes)>8 or any(not CODE.fullmatch(c) for c in codes):raise ValueError("Invalid query batch")
    values=" ".join('"'+c+'"' for c in codes)
    query="SELECT DISTINCT ?code ?item ?image WHERE { VALUES ?code { "+values+" } ?item wdt:P374 ?code; wdt:P18 ?image. } ORDER BY ?code ?image"
    obj,sha=get(SPARQL,{"format":"json","query":query})
    rows=obj.get("results",{}).get("bindings")
    if not isinstance(rows,list):raise ValueError("Invalid Wikidata result")
    return rows,sha
def clean(s):
    return " ".join(html.unescape(re.sub(r"<[^>]*>"," ",str(s or ""))).split())
def verified(info):
    md=info.get("extmetadata",{})
    licence=clean(md.get("LicenseShortName",{}).get("value"));author=clean(md.get("Artist",{}).get("value"))
    if not LICENCE.fullmatch(licence) or not author or info.get("mime") not in {"image/jpeg","image/png","image/webp"}:return None
    if min(info.get("width",0),info.get("height",0))<300:return None
    url=info.get("descriptionurl","")
    u=urllib.parse.urlsplit(url)
    if u.scheme!="https" or u.hostname!="commons.wikimedia.org" or not u.path.startswith("/wiki/File:"):return None
    return {"author":author,"licence":licence,"file_page":url,"width":info["width"],"height":info["height"]}
def commons(files):
    if not files:return {}
    if len(files)>24:raise ValueError("Commons request exceeds budget")
    obj,_=get(COMMONS,{"action":"query","titles":"|".join("File:"+n for n in files),"redirects":"1","prop":"imageinfo","iiprop":"url|size|mime|extmetadata","iiextmetadatafilter":"Artist|LicenseShortName","format":"json","formatversion":"2","maxlag":"5"})
    if "continue" in obj:raise ValueError("Incomplete Commons response")
    q=obj.get("query",{})
    changes={r["from"]:r["to"] for r in q.get("normalized",[])+q.get("redirects",[])}
    pages={p.get("title"):p for p in q.get("pages",[])}
    result={}
    for file in files:
        title="File:"+file;seen=set()
        while title in changes:
            if title in seen:raise ValueError("Commons redirect cycle")
            seen.add(title);title=changes[title]
        p=pages.get(title,{})
        infos=p.get("imageinfo",[])
        if len(infos)==1:
            meta=verified(infos[0])
            if meta:result[file]=dict(meta,file_key=title[5:])
    return result
def main():
    a=argparse.ArgumentParser();a.add_argument("--output",type=pathlib.Path,required=True);a.add_argument("--per-band",type=int,default=12);a.add_argument("--skip",type=int,default=0);args=a.parse_args()
    if not 1<=args.per_band<=48 or not 0<=args.skip<=48:raise ValueError("Invalid pilot budget")
    args.output.mkdir(parents=True,exist_ok=True)
    data,geo_sha=get(GEO)
    bycode=municipalities(data)
    if not 33000<=len(bycode)<=37000:raise ValueError("Unexpected metropolitan commune count")
    selected,totals=panel(bycode,args.per_band,args.skip)
    if len(selected)!=4*args.per_band:raise ValueError("Incomplete panel")
    records=[];errors=[];hashes=[]
    for offset in range(0,len(selected),8):
        batch=selected[offset:offset+8]
        try:
            rows,sha=wikidata([r["code"] for r in batch]);hashes.append(sha)
            mapped={r["code"]:candidates(r["code"],rows) for r in batch}
            files=list(dict.fromkeys(f for _,ff in mapped.values() for f in ff))
            time.sleep(1.5)
            metadata=commons(files)
            for r in batch:
                status,ff=mapped[r["code"]]
                picked=next((metadata[f] for f in ff if f in metadata),None)
                records.append(dict(r,status="metadata_eligible" if picked else ("no_eligible_licence_or_metadata" if ff else status),candidate_files=ff,photo=picked))
        except (OSError,ValueError,RuntimeError) as e:
            errors.append({"batch":offset,"error":str(e)[:250]});break
        time.sleep(2)
    report={"scope":"metropolitan commune pilot","official_communes":len(bycode),"population_band_totals":totals,"geo_response_sha256":geo_sha,
            "wikidata_response_sha256":hashes,"panel_size":len(selected),"skip_per_band":args.skip,"completed":len(records),"metadata_eligible":sum(r["photo"] is not None for r in records),
            "by_band":{b:dict(collections.Counter(r["status"] for r in records if r["band"]==b)) for b,_,_ in BANDS},
            "errors":errors,"visual_validation_count":0,"published":0,
            "note":"Sample is stratified by population, not a national census. P18 is a Wikidata representative image, not an official municipal endorsement. Licence metadata is checked, subject appearance is not visually reviewed. Existing photos are unchanged."}
    for name,obj in (("summary",report),("panel",selected),("records",records)):
        (args.output/(name+".json")).write_text(json.dumps(obj,ensure_ascii=False,indent=2))
    print("COMMUNE_PHOTO_PILOT",json.dumps(report,ensure_ascii=False),flush=True)
    if errors:raise SystemExit(2)
if __name__=="__main__":main()
