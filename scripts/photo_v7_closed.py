"""Verify V7 closure, preserve old blobs, and measure frozen catalogue coverage.
No network/image searches and no publication. Run from repository root.
"""
import collections,json,pathlib,subprocess,re,argparse,hashlib
ROOT=pathlib.Path(__file__).resolve().parents[1]
def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def main():
 p=argparse.ArgumentParser();p.add_argument("--catalogue",type=pathlib.Path);p.add_argument("--out",type=pathlib.Path);a=p.parse_args()
 base=ROOT/"data/photo-approved"; audit=ROOT/"data/photo-audit"
 s=read(audit/"v7-summary.json");d=read(audit/"v7-decisions.json")
 old={};new={}
 for n,sha in s["old_blob_shas"].items():
  f=base/(n+".json")
  assert subprocess.check_output(["git","hash-object",str(f)],text=True).strip()==sha,n
  for r in read(f)["photos"]:assert r["id"] not in old;old[r["id"]]=r
 assert len(old)==853
 doc=read(base/"v7-approved.json")
 decisions={r["id"]:r for r in d["decisions"]}
 assert len(decisions)==1653 and collections.Counter(r["verdict"] for r in decisions.values())=={"correct":954,"incorrect":222,"incertain":477}
 for r in doc["photos"]:
  assert r["id"] not in old and r["id"] not in new
  assert decisions[r["id"]]["verdict"]=="correct" and decisions[r["id"]]["pageid"]==r["pageid"]
  assert r["auteur"] and r["source_commons"] and r["photo_url"] and r["license_url"]
  assert re.fullmatch(r"CC0|CC BY(?:-SA)? [1-4]\.\d",r["licence"])
  new[r["id"]]=r
 assert len(new)==doc["approved_count"]==945
 assert len({r["pageid"] for r in new.values()})==945
 assert not {str(r["pageid"]) for r in old.values()}&{r["pageid"] for r in new.values()}
 assert {k for k,v in decisions.items() if v["verdict"]=="correct"}-new.keys()=={r["id"] for r in d["duplicate_holds"]}
 assert len(d["exceptional_manual_pending"])==9
 assert hashlib.sha256((ROOT/"rarity-frozen-v1.json").read_bytes()).hexdigest()=="6ac6fb55395d3ad23cd529bc448fe12dfcec8fdd34c1a7e431c67b8f45ab2db4"
 registry=read(ROOT/"rarity-frozen-v1.json")
 registry={k:("classique","remarquable","exceptionnelle").index(v) if isinstance(v,str) else v for k,v in registry.items()}
 assert len(registry)==181727
 assert set(new)<=set(registry) and set(old)<=set(registry)
 tiers=("classique","remarquable","exceptionnelle")
 for k,r in new.items():assert tiers[registry[k]]==r["rarete"]
 excluded=set(read(audit/"catalogue-exclusions.json")["remove_place_ids"])
 coverage={}
 if a.catalogue:
  aliases=read(a.catalogue/"atlas-v1-delivery/aliases.json");overrides=read(a.catalogue/"atlas-v1-delivery/canonical-overrides.json")
  places={}
  for f in sorted((a.catalogue/"enrichi").glob("*/lieux/*.json")):
   if f.name=="index.json":continue
   for r in read(f)["elements"]:
    k=str(r["id"])
    if k not in aliases:places.setdefault(k,r)
  for k,o in overrides.items():
   if k in places:places[k].update(o)
  assert set(registry)<=set(places)
  for tier,label in enumerate(tiers):
   ids={k for k,v in registry.items() if v==tier and k not in excluded}
   baseline={k for k in ids if places[k].get("img")}
   prev={k for k in old if k in ids and not old[k].get("recadrage")}
   added=ids&new.keys()
   coverage[label]={"places":len(ids),"before":len(baseline),"after_previous":len(baseline|prev),"after_v7":len(baseline|prev|added),"v7_increment":len(added-(baseline|prev))}
 report={"old":len(old),"new":len(new),"total":len(old)+len(new),"coverage":coverage,"excluded":sorted(excluded),"pending_manual":d["exceptional_manual_pending"],"published":0}
 if a.out:
  a.out.mkdir(parents=True,exist_ok=True)
  (a.out/"summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
  ready={k:r for k,r in (old|new).items() if not r.get("recadrage")}
  (a.out/"photo-overlay.json").write_text(json.dumps(ready,ensure_ascii=False,separators=(",",":")))
 print("V7_CLOSURE_OK",json.dumps(report,ensure_ascii=False))
if __name__=="__main__":main()
