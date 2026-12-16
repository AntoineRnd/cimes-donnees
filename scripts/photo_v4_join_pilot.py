"""V4 pilot A: exact-ID joins, saved evidence, batch metadata. No per-place API search."""
import argparse,collections,hashlib,json,pathlib,re,time,urllib.parse,urllib.request
from photo_v4_recover import load_frozen,coords,distance
from photo_batch_fast import chunks,file_key
from rarity_frozen_delivery import EXPECTED
WD="https://www.wikidata.org/w/api.php"
COMMONS="https://commons.wikimedia.org/w/api.php"
LABELS=("classique","remarquable","exceptionnelle")
def values(entity,prop):
    return [c.get("mainsnak",{}).get("datavalue",{}).get("value") for c in entity.get("claims",{}).get(prop,[]) if c.get("rank")!="deprecated"]
def photo_name(value):
    if not isinstance(value,str):return None
    if value.startswith("File:"):value=value[5:]
    if value.startswith("https://commons.wikimedia.org/wiki/File:"):value=urllib.parse.unquote(value.split("File:",1)[1])
    if not re.fullmatch(r"[^|<>:/\\]+\.(?:jpe?g|png|webp)",value,re.I):return None
    return value.replace("_"," ").strip()
def licence(metadata):
    def val(k):return str(metadata.get(k,{}).get("value","")).strip()
    name,url,artist=val("LicenseShortName"),val("LicenseUrl"),val("Artist")
    if val("Restrictions"):return None
    # Match the actual license URL, never a permissive substring.
    u=urllib.parse.urlparse(url)
    if u.scheme not in ("https","http"):return None
    host=(u.hostname or "").lower();p=u.path.rstrip("/")
    if host in ("creativecommons.org","www.creativecommons.org"):
        m=re.fullmatch(r"/licenses/(by|by-sa)/(1\.0|2\.0|2\.5|3\.0|4\.0)(?:/[a-z]{2}(?:-[a-z]{2})?)?(?:/deed(?:\.[a-z-]+)?|/legalcode(?:\.[a-z-]+)?)?",p,re.I)
        if m and artist:return {"licence":name,"license_url":url,"artist":artist}
        if re.fullmatch(r"/publicdomain/(zero/1\.0|mark/1\.0)(?:/deed(?:\.[a-z-]+)?)?",p):return {"licence":name,"license_url":url,"artist":artist}
    if host in ("www.etalab.gouv.fr","etalab.gouv.fr","www.data.gouv.fr","data.gouv.fr") and artist and re.search(r"licen[cs]e[-_/ ]ouverte|open[-_/ ]licen[cs]e",p,re.I) and re.search(r"licence ouverte|open licen[cs]e",name,re.I):
        return {"licence":name,"license_url":url,"artist":artist}
    return None
class BatchAPI:
    def __init__(self,cache,budget=50):
        self.cache=cache;cache.mkdir(parents=True,exist_ok=True)
        self.budget=budget;self.calls=0;self.hits=0;self.errors=[]
        self.paused=False;self.transient_retries=0
    def __call__(self,url,params):
        params={**params,"format":"json","maxlag":"5"}
        key=hashlib.sha256((url+"?"+urllib.parse.urlencode(sorted(params.items()))).encode()).hexdigest()
        f=self.cache/(key+".json")
        if f.exists():self.hits+=1;return json.loads(f.read_text())
        if self.paused or self.calls>=self.budget:return {}
        for attempt in range(2):
            if self.calls>=self.budget:break
            self.calls+=1
            transient=False;retry_after=60
            try:
                time.sleep(.8)
                req=urllib.request.Request(url,data=urllib.parse.urlencode(params).encode(),headers={"User-Agent":"CIMES-PhotoAudit/4.0 (https://github.com/AntoineRnd/cimes-donnees; batch read only)"})
                with urllib.request.urlopen(req,timeout=25) as res:
                    j=json.load(res)
                    retry_after=max(60,int(res.headers.get("Retry-After","60"))) if res.headers.get("Retry-After","60").isdigit() else 60
                if "error" in j:
                    transient=j["error"].get("code")=="maxlag"
                    raise ValueError(str(j["error"]))
                f.write_text(json.dumps(j,ensure_ascii=False));return j
            except Exception as e:
                transient=transient or getattr(e,"code",None) in (429,503)
                headers=getattr(e,"headers",None)
                if headers and str(headers.get("Retry-After","")).isdigit():retry_after=max(retry_after,int(headers["Retry-After"]))
                if transient and attempt==0 and self.calls<self.budget and retry_after<=120:
                    self.transient_retries+=1
                    print(f"Service busy; honoring backoff of {retry_after}s",flush=True)
                    time.sleep(retry_after)
                    continue
                self.errors.append(str(e)[:300])
                if transient:self.paused=True
                return {}
        return {}
def load_catalogue(root):
    aliases=json.loads((root/"atlas-v1-delivery/aliases.json").read_text())
    overrides=json.loads((root/"atlas-v1-delivery/canonical-overrides.json").read_text())
    places={}
    for f in sorted((root/"enrichi").glob("*/lieux/*.json")):
        if f.name=="index.json":continue
        for p in json.loads(f.read_text())["elements"]:
            k=str(p["id"])
            if k not in aliases:places.setdefault(k,{**p,"id":k})
    for k,p in overrides.items():
        if k in places:places[k].update(p)
    return places
def main():
    parser=argparse.ArgumentParser()
    for arg in ("catalogue","registry","departments","saved","output","cache"):
        parser.add_argument("--"+arg,type=pathlib.Path,required=True)
    a=parser.parse_args();start=time.monotonic()
    rarity=load_frozen(a.registry,EXPECTED)
    assert collections.Counter(rarity.values())=={0:122109,1:56086,2:3532}
    places=load_catalogue(a.catalogue)
    assert set(rarity)<=set(places)
    saved={r["id"]:r for r in json.loads(a.saved.read_text())}
    deps=json.loads(a.departments.read_text())
    assert deps["registry_sha256"]==EXPECTED
    coverage={}
    for tier in (2,1,0):
        ids=[k for k,v in rarity.items() if v==tier]
        missing=[k for k in ids if not places[k].get("img")]
        coverage[LABELS[tier]]={"total":len(ids),"references":len(ids)-len(missing),"missing":len(missing)}
    sample=[];seen=set()
    for dep,ids in deps["departments"].items():
        assert set(ids)<=set(rarity)
        missing=[k for k in ids if not places[k].get("img") and k not in seen]
        # Include every missing exceptional, then deterministic random representative remainder.
        missing.sort(key=lambda k:(rarity[k]!=2,hashlib.sha256(k.encode()).hexdigest()))
        for k in missing[:500]:sample.append({**places[k],"department":dep,"rarity":rarity[k]});seen.add(k)
    api=BatchAPI(a.cache)
    qids=[p["wd"] for p in sample if re.fullmatch(r"Q[1-9]\d*",str(p.get("wd","")))]
    entities={}
    for group in chunks(qids,50):
        j=api(WD,{"action":"wbgetentities","ids":"|".join(group),"props":"claims"})
        entities.update(j.get("entities",{}))
    candidates={};unresolved={}
    for p in sample:
        pid=p["id"];entity=entities.get(p.get("wd"),{})
        # QID coordinates are subject coordinates; a contradiction blocks the entity.
        ds=[]
        for c in values(entity,"P625"):
            if isinstance(c,dict) and coords(p):
                q=coords({"lat":c.get("latitude"),"lon":c.get("longitude")})
                if q:ds.append(distance(coords(p),q))
        if ds and min(ds)>(5000 if p.get("c")=="sommet" else 2000):
            unresolved[pid]="qid_distance_conflict";continue
        options=[]
        for key in ("wikimedia_commons","image"):
            v=p.get(key)
            if isinstance(v,str) and (v.startswith("File:") or v.startswith("https://commons.wikimedia.org/wiki/File:")):
                if n:=photo_name(v):options.append((n,"osm:"+key))
        for prop in ("P18","P8592","P4291","P3451"):
            for v in values(entity,prop):
                if n:=photo_name(v):options.append((n,"wikidata:"+prop))
        if options:candidates[pid]={"file":options[0][0],"source":options[0][1],"qid":p.get("wd"),"qid_distance_m":round(min(ds)) if ds else None}
        else:unresolved[pid]="source_unavailable" if p.get("wd") and p["wd"] not in entities else "no_direct_image"
    pages={}
    for group in chunks([c["file"] for c in candidates.values()],50):
        j=api(COMMONS,{"action":"query","titles":"|".join("File:"+n for n in group),"prop":"imageinfo|coordinates","coprimary":"all","iiprop":"url|size|mime|extmetadata","iiextmetadatafilter":"Artist|LicenseShortName|LicenseUrl|Restrictions","iiurlwidth":"330","redirects":"1"})
        query=j.get("query",{})
        for page in query.get("pages",{}).values():
            if page.get("imageinfo"):pages[file_key(page["title"])]=page
        for entry in query.get("redirects",[])+query.get("normalized",[]):
            if file_key(entry["to"]) in pages:pages[file_key(entry["from"])]=pages[file_key(entry["to"])]
    rows=[]
    for p in sample:
        pid=p["id"];c=candidates.get(pid);old=saved.get(pid,{})
        row={"id":pid,"name":p.get("n"),"department":p["department"],"rarity":LABELS[p["rarity"]],"type":p.get("c"),"lat":p.get("lat"),"lon":p.get("lon"),"old_attempted":bool(old),"old_complete":old.get("search_complete",False),"old_nearby_review":any(e.get("status")=="nearby_review" for e in old.get("evidence",[])),"status":unresolved.get(pid,"no_metadata")}
        if c:
            row.update(c)
            page=pages.get(file_key(c["file"]))
            if page:
                ii=page["imageinfo"][0];rights=licence(ii.get("extmetadata",{}))
                ds=[distance(coords(p),q) for x in page.get("coordinates",[]) if x.get("globe","earth")=="earth" and (q:=coords(x)) and coords(p)]
                if ds and min(ds)>(5000 if p.get("c")=="sommet" else 2000):row["status"]="rejected_distance"
                elif not rights:row["status"]="licence_unconfirmed"
                elif min(ii.get("width",0),ii.get("height",0))<400 or ii.get("mime") not in ("image/jpeg","image/png","image/webp"):row["status"]="image_quality_hold"
                else:
                    row.update(rights);row.update({"status":"exact_id_candidate_visual_review","thumb":ii.get("thumburl"),"page":ii.get("descriptionurl"),"file_distance_m":round(min(ds)) if ds else None})
        rows.append(row)
    summary={"frozen_sha256":EXPECTED,"coverage":coverage,"pilot_size":len(rows),"by_department":dict(collections.Counter(r["department"] for r in rows)),"statuses":dict(collections.Counter(r["status"] for r in rows)),"old_overlap":sum(r["old_attempted"] for r in rows),"old_overlap_complete":sum(r["old_complete"] for r in rows),"old_overlap_nearby":sum(r["old_nearby_review"] for r in rows),"new_overlap_exact_id_candidates":sum(r["old_attempted"] and r["status"]=="exact_id_candidate_visual_review" for r in rows),"calls":api.calls,"cache_hits":api.hits,"errors":api.errors,"service_paused":api.paused,"transient_retries":api.transient_retries,"elapsed_seconds":round(time.monotonic()-start,1),"visual_validated":0,"published":0}
    a.output.mkdir(parents=True,exist_ok=True)
    for name,obj in (("summary.json",summary),("pilot-rows.json",rows),("missing-exceptional.json",[places[k] for k,v in rarity.items() if v==2 and not places[k].get("img")])):
        (a.output/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2))
    print(json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
