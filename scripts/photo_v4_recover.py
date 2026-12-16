"""Recover all saved photo audits without querying Wikimedia or changing catalogue.
The frozen rarity registry is an explicit input; never silently use old shards.
This stage saves evidence, not publication authorizations."""
import argparse,collections,hashlib,json,math,pathlib,re

def reports(root):
    for f in sorted(root.rglob("*.json")):
        if f.name not in ("baseline.json","deep.json","photo-audit.json") and not f.name.endswith("-audit.json"):continue
        j=json.loads(f.read_text())
        if not isinstance(j,dict) or not isinstance(j.get("results"),list):raise ValueError(f"Invalid audit {f}")
        if j.get("searched",len(j["results"]))!=len(j["results"]):raise ValueError(f"Invalid count {f}")
        yield f,j

def coords(x):
    try:
        lat,lon=float(x["lat"]),float(x["lon"])
        if math.isfinite(lat) and math.isfinite(lon) and abs(lat)<=90 and abs(lon)<=180:return lat,lon
    except (TypeError,KeyError,ValueError):pass
    return None

def distance(a,b):
    lat1,lon1,lat2,lon2=map(math.radians,(*a,*b))
    x=math.sin((lat2-lat1)/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 12742000*math.asin(math.sqrt(max(0,min(1,x))))

def assess(place,candidate):
    if candidate.get("identity_hold") or candidate.get("quality")=="reject" or candidate.get("visual_feedback")=="rejected" or candidate.get("identity_assessment") in ("wrong_subject","suspected_mismatch"):
        return "rejected_identity",None
    p=coords(place)
    c=[coords(x) for x in candidate.get("coordinates",[]) or [] if isinstance(x,dict) and x.get("globe","earth") in ("earth","http://www.wikidata.org/entity/Q2")]
    ds=[distance(p,x) for x in c if p and x]
    d=min(ds) if ds else None
    limit=5000 if place.get("type")=="sommet" else 2000
    if d is not None and d>limit:return "rejected_distance",round(d)
    if d is None:return "identity_unconfirmed",None
    if candidate.get("quality") in ("review","priority_review") and d<=1000:return "nearby_review",round(d)
    return "additional_evidence_needed",round(d)

def ingest(root):
    places={};counts=collections.Counter();sources=[]
    for f,j in reports(root):
        sources.append({"path":str(f.relative_to(root)),"rows":len(j["results"]),"errors":j.get("errors",{})})
        for r in j["results"]:
            pid=str(r["id"])
            row=places.setdefault(pid,{"id":pid,"name":r.get("name"),"type":r.get("type"),"region":r.get("region"),"lat":r.get("lat"),"lon":r.get("lon"),"existing":r.get("existing"),"attempts":[],"evidence":[]})
            # Old reports without per-row errors cannot certify a complete search.
            complete=not r.get("request_errors",j.get("errors",{}))
            row["attempts"].append({"source":str(f.relative_to(root)),"complete":complete})
            for c in r.get("candidates",[]):
                status,d=assess(r,c);counts[status]+=1
                row["evidence"].append({"source":str(f.relative_to(root)),"status":status,"distance_m":d,"candidate":c})
    return places,counts,sources

def load_frozen(path,expected_sha):
    # Accept the exact frozen source labels and normalize in memory.
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected_sha:raise ValueError("Frozen rarity checksum mismatch")
    j=json.loads(raw)
    if not isinstance(j,dict) or not j:raise ValueError("Invalid frozen rarity mapping")
    labels={"classique":0,"remarquable":1,"exceptionnelle":2}
    if all(isinstance(v,str) and v in labels for v in j.values()):return {k:labels[v] for k,v in j.items()}
    if any(type(v) is not int or v not in (0,1,2) for v in j.values()):raise ValueError("Invalid frozen rarity mapping")
    return j

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--inputs",type=pathlib.Path,required=True)
    p.add_argument("--output",type=pathlib.Path,required=True)
    p.add_argument("--frozen-registry",type=pathlib.Path)
    p.add_argument("--registry-sha256")
    a=p.parse_args()
    if bool(a.frozen_registry)!=bool(a.registry_sha256):p.error("Provide frozen registry AND checksum together")
    rarity=load_frozen(a.frozen_registry,a.registry_sha256) if a.frozen_registry else None
    places,counts,sources=ingest(a.inputs)
    assert sources,"No saved audits"
    for row in places.values():
        row["rarity"]=rarity.get(row["id"]) if rarity else None
        row["search_complete"]=any(x["complete"] for x in row["attempts"])
    summary={"reports":len(sources),"attempted_rows":sum(x["rows"] for x in sources),"unique_places":len(places),"complete_places":sum(r["search_complete"] for r in places.values()),"nearby_review_places":sum(any(e["status"]=="nearby_review" for e in r["evidence"]) for r in places.values()),"candidate_status_counts":dict(counts),"registry_status":"verified" if rarity else "missing_not_classified","approved":0,"published":0,"network_photo_requests":0}
    a.output.mkdir(parents=True,exist_ok=True)
    for name,value in (("saved-evidence.json",list(places.values())),("summary.json",summary),("sources.json",sources),("attempted-ids.json",sorted(places))):
        (a.output/name).write_text(json.dumps(value,ensure_ascii=False))
    print(json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
