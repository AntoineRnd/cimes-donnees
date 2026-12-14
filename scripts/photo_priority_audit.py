"""Read-only photo coverage audit against the exact Atlas V1 rarity delivery.

Compare the pinned Atlas catalogue and the separate CW5 input snapshot.
No change to rarity, identity, catalogue, publication or app.
"""
import argparse
import collections
import hashlib
import json
import pathlib

LEVELS=("classique","remarquable","exceptionnelle")
EXPECTED_RARITY="82263f089ca04965e8cf092278ecbea5b08501736d07af08c996f66aa1beb1c1"
ATLAS="f286448a96c1d44420cbfac1b6139e38d3b81b06"
CW5="c5fe684ba97e2607b8fba6da49b236f182834879"

def read(p): return json.loads(p.read_bytes())
def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode("utf-8")).hexdigest()

def checksum_matches(path,expected):
    # The qualified registry uses canonical JSON digests; individual
    # delivery files may use the exact byte digest. Never skip either check.
    return expected in (digest(read(path)),hashlib.sha256(path.read_bytes()).hexdigest())
def shard_id(s):
    h=2166136261
    for ch in s:
        h=((h^ord(ch))*16777619)&0xffffffff
    return f"{h&255:02x}"

def load_registry(root):
    root=root/"atlas-v1-delivery"
    m=read(root/"manifest.json")
    if m["raritySha256"]!=EXPECTED_RARITY: raise ValueError("Unexpected rarity manifest")
    aliases=read(root/"aliases.json")
    overrides=read(root/"canonical-overrides.json")
    if not checksum_matches(root/"aliases.json",m["aliasSha256"]) or not checksum_matches(root/"canonical-overrides.json",m["overrideSha256"]):
        raise ValueError("Identity files do not match manifest")
    if len(m["shards"])!=256: raise ValueError("Incomplete registry")
    levels={}
    for s,meta in sorted(m["shards"].items()):
        path=root/"shards"/(s+".json")
        if not checksum_matches(path,meta["sha256"]): raise ValueError("Shard checksum mismatch: "+s)
        rows=read(path)
        if len(rows)!=meta["count"]: raise ValueError("Shard size mismatch: "+s)
        for i,v in rows.items():
            if i in levels or type(v)!=int or not 0<=v<=2 or shard_id(i)!=s: raise ValueError("Invalid rarity entry: "+i)
            levels[i]=v
    if dict(collections.Counter(LEVELS[v] for v in levels.values()))!=m["counts"]: raise ValueError("Registry totals differ")
    if digest({i:LEVELS[v] for i,v in levels.items()})!=EXPECTED_RARITY: raise ValueError("Reconstructed rarity registry digest mismatch")
    return levels,aliases,overrides,m

def catalogue(root):
    raw={};regions=collections.defaultdict(set);conflicts=set()
    folders=sorted(root.glob("*/lieux"))
    if len(folders)!=22: raise ValueError("Expected 22 catalogue regions; found "+str(len(folders)))
    for folder in folders:
        tiles=sorted(p for p in folder.glob("*.json") if p.name!="index.json")
        if not tiles: raise ValueError("Empty region: "+str(folder))
        for path in tiles:
            for p in read(path)["elements"]:
                i=str(p["id"])
                if i in raw and any(raw[i].get(k)!=p.get(k) for k in ("n","lat","lon","img","wd","unnamed")): conflicts.add(i)
                raw.setdefault(i,p)
                regions[i].add(folder.parent.name)
    return raw,regions,conflicts

def canonicalize(raw,regions,aliases,overrides,apply_overrides):
    groups=collections.defaultdict(list)
    for i in raw: groups[aliases.get(i,i)].append(i)
    for i,ids in groups.items():
        p=dict(raw[i if i in ids else ids[0]])
        # Matches the qualified Atlas territory identity rule; for CW5 retain
        # actual raw record metadata, without pretending overrides were deployed.
        if apply_overrides and i in overrides:p.update(overrides[i])
        yield i,p,sorted(ids),sorted(set().union(*(regions[j] for j in ids)))

def rarity(i,p,levels):
    # The current map lookup explicitly treats unnamed places as classic.
    if p.get("unnamed"):return "classique"
    return LEVELS[levels[i]] if i in levels else "non_classee"

def has_photo(p):
    return isinstance(p.get("img"),str) and bool(p["img"].strip())

def audit(root,levels,aliases,overrides,apply_overrides):
    raw,regions,conflicts=catalogue(root)
    counts=collections.defaultdict(collections.Counter)
    kinds=collections.defaultdict(collections.Counter)
    priority=[]
    matched=set()
    for i,p,ids,rs in canonicalize(raw,regions,aliases,overrides,apply_overrides):
        level=rarity(i,p,levels)
        matched.add(i)
        photo=has_photo(p)
        counts[level]["total"]+=1
        counts[level]["with_photo_reference"]+=int(photo)
        counts[level]["missing_photo"]+=int(not photo)
        counts[level]["with_description_field"]+=int(isinstance(p.get("desc"),str) and bool(p["desc"].strip()))
        counts[level]["missing_photo_with_qid"]+=int(not photo and bool(p.get("wd")))
        counts[level]["conflicting_records"]+=int(any(j in conflicts for j in ids))
        if not photo and level in ("remarquable","exceptionnelle"):
            kinds[level][p.get("c") or "unknown"]+=1
            priority.append({"id":i,"raw_ids":ids,"name":p.get("n"),"rarity":level,"category":p.get("c"),"lat":p.get("lat"),"lon":p.get("lon"),"qid":p.get("wd"),"regions":rs,"conflict":any(j in conflicts for j in ids)})
    result={}
    for level in (*LEVELS,"non_classee"):
        v=counts[level]
        result[level]={k:v[k] for k in ("total","with_photo_reference","missing_photo","with_description_field","missing_photo_with_qid","conflicting_records")}
        result[level]["photo_reference_pct"]=round(100*v["with_photo_reference"]/v["total"],2) if v["total"] else None
    priority.sort(key=lambda p:(p["rarity"]!="exceptionnelle",p["conflict"],not bool(p["qid"]),p["id"]))
    return {"raw_unique_ids":len(raw),"canonical_places":len(matched),"registry_ids_not_in_catalogue":len(set(levels)-matched),"raw_conflicts":len(conflicts),"by_rarity":result,"priority_missing_by_category":{k:dict(v) for k,v in kinds.items()}},priority

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--atlas-root",type=pathlib.Path,required=True)
    a.add_argument("--cw5-root",type=pathlib.Path,required=True)
    a.add_argument("--output",type=pathlib.Path,default=pathlib.Path("photo-priority-audit"))
    args=a.parse_args()
    levels,aliases,overrides,m=load_registry(args.atlas_root)
    args.output.mkdir(parents=True,exist_ok=True)
    report={"registry_commit":ATLAS,"registry_counts":m["counts"],"publication_approved":0,
            "note":"Photo field presence only; not verified visual quality, licensing or actual iPhone availability. Description field is not a validated history. CW5 snapshot is the pinned reconstruction input, not a claim about the final iPhone integration."}
    for label,root,override,commit in [("atlas_v1",args.atlas_root/"enrichi",True,ATLAS),("cw5_input",args.cw5_root/"data",False,CW5)]:
        summary,priority=audit(root,levels,aliases,overrides,override)
        report[label]={"catalogue_commit":commit,**summary}
        (args.output/(label+"-missing-priority.json")).write_text(json.dumps(priority,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
        print(label,json.dumps(summary,ensure_ascii=False),flush=True)
    (args.output/"summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")

if __name__=="__main__":main()
