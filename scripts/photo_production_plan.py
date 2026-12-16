"""Build resumable photo enrichment batches from the immutable catalogue.
Never edit catalogue geometry, rarity, or existing photographs."""
import argparse,collections,hashlib,json,pathlib
p=argparse.ArgumentParser()
p.add_argument("--root",type=pathlib.Path,required=True)
p.add_argument("--saved",type=pathlib.Path,required=True)
p.add_argument("--out",type=pathlib.Path,required=True)
p.add_argument("--size",type=int,default=500)
a=p.parse_args()
rarity={k:v for f in (a.root/"atlas-v1-delivery/shards").glob("*.json") for k,v in json.loads(f.read_text()).items()}
assert len(rarity)==181727
aliases=json.loads((a.root/"atlas-v1-delivery/aliases.json").read_text())
overrides=json.loads((a.root/"atlas-v1-delivery/canonical-overrides.json").read_text())
places={}
for f in sorted((a.root/"enrichi").glob("*/lieux/*.json")):
    if f.name=="index.json":continue
    for r in json.loads(f.read_text())["elements"]:
        k=str(r["id"])
        if k not in aliases:places.setdefault(k,{**r,"region":f.parent.parent.name})
for k,r in overrides.items():
    if k in places:places[k].update(r)
seen=set()
for f in a.saved.rglob("*.json"):
    if f.name in ("photo-audit.json","baseline.json","deep.json"):
        seen.update(str(r["id"]) for r in json.loads(f.read_text())["results"])
a.out.mkdir(parents=True,exist_ok=True)
manifest={"catalogue":"f286448a96c1d44420cbfac1b6139e38d3b81b06","saved_audited":len(seen),"tiers":{},"unmatched":0}
for tier in (2,1,0):
    missing=[k for k,r in places.items() if rarity.get(k)==tier and not r.get("img") and r.get("n") and not r.get("unnamed")]
    todo=[k for k in missing if k not in seen]
    todo.sort(key=lambda k:(places[k].get("c")=="sommet" if tier==2 else False,hashlib.sha256(k.encode()).hexdigest()))
    batches=[]
    for i in range(0,len(todo),a.size):
        name=f"tier-{tier}-{i//a.size:04}.json"
        ids=todo[i:i+a.size]
        (a.out/name).write_text(json.dumps(ids))
        batches.append({"file":name,"count":len(ids)})
    manifest["tiers"][str(tier)]={"missing":len(missing),"already_audited":len(missing)-len(todo),"remaining":len(todo),"batches":batches}
manifest["unmatched"]=sum(k not in rarity for k in places)
(a.out/"manifest.json").write_text(json.dumps(manifest,indent=2))
print(json.dumps({**manifest,"tiers":{k:{**v,"batches":len(v["batches"])} for k,v in manifest["tiers"].items()}},ensure_ascii=False))
