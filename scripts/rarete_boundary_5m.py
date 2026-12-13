#!/usr/bin/env python3
"""Read-only comparison of current territorial inventory with the 2026 Etalab 5m source.
No point snapping, no alias activation, no change to walking masks or live catalogue."""
import argparse, collections, gzip, hashlib, json, pathlib, re
import ijson
from shapely import make_valid
from shapely.geometry import shape, Point
from shapely.strtree import STRtree
from rarete_atlas_staging import load, eligible, digest, write, global_matches

RARITY="6f7f427f1923f7cfacfb1033d66156622956fe9d5682810e01074db09adea039"
LEVELS=("classique","remarquable","exceptionnelle")
PARENTS={"75056","69123","13055"}
ARR={str(75100+n) for n in range(1,21)}|{str(69380+n) for n in range(1,10)}|{str(13200+n) for n in range(1,17)}
def sha_file(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()
def build(path):
    codes=[];geoms=[];names={};bad=[]
    with gzip.open(path,"rb") as f:
        for feature in ijson.items(f,"features.item",use_float=True):
            p=feature["properties"];code=str(p.get("code") or p.get("insee") or p.get("INSEE_COM") or "")
            if not re.fullmatch(r"(?:[0-9]{5}|2[AB][0-9]{3})",code) or code.startswith(("97","98")) or code in PARENTS:continue
            if not feature.get("geometry"):
                bad.append(code);continue
            g=make_valid(shape(feature["geometry"]))
            parts=[g] if g.geom_type in ("Polygon","MultiPolygon") else [x for x in getattr(g,"geoms",[]) if x.geom_type in ("Polygon","MultiPolygon")]
            parts=[x for x in parts if not x.is_empty]
            if not parts:
                bad.append(code);continue
            names[code]=p.get("nom") or p.get("NOM") or p.get("name") or code
            for part in parts:geoms.append(part);codes.append(code)
    assert len(names)>34000 and ARR<=set(names), (len(names),sorted(ARR-set(names)))
    return STRtree(geoms),codes,names,bad
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--source",type=pathlib.Path,default=pathlib.Path("enrichi"))
    ap.add_argument("--audit",type=pathlib.Path,required=True)
    ap.add_argument("--geometry",type=pathlib.Path,required=True)
    ap.add_argument("--out",type=pathlib.Path,required=True)
    a=ap.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    old=json.loads((a.audit/"territory-index-candidate.json").read_text())
    m=json.loads((a.audit/"candidate-rarity.json").read_text())
    assert old["rarity_sha256"]==RARITY and digest(m)==RARITY
    source,versions,_,conflicts=load(a.source)
    assert versions==old["catalogue_versions"] and not conflicts
    prior={}
    for code,row in old["territories"].items():
        for tier,ids in enumerate(row["ids"]):
            for ident in ids:
                assert ident not in prior and m[ident]==LEVELS[tier]
                prior[ident]=code
    prior_unassigned=set(old["unresolved_ids"])
    assert len(prior)==176663 and len(prior_unassigned)==5078
    assert set(prior).isdisjoint(prior_unassigned)
    assert set(prior)|prior_unassigned=={k for k,p in source.items() if eligible(p)}
    tree,codes,names,bad=build(a.geometry)
    old_codes=set(old["territories"])
    missing=sorted(old_codes-set(names));extra=sorted(set(names)-old_codes)
    # A missing administrative code prevents a replacement, but remains visible in audit.
    index={c:{"name":old["territories"].get(c,{}).get("name",name),"ids":[[],[],[]]} for c,name in sorted(names.items())}
    changed=[];unresolved=[];recovered=[];stats=collections.Counter()
    for ident in sorted(set(prior)|prior_unassigned):
        p=source[ident];matches=global_matches(Point(p["lon"],p["lat"]),tree,codes)
        before=prior.get(ident)
        after=matches[0] if len(matches)==1 else None
        if after is not None:
            index[after]["ids"][LEVELS.index(m[ident])].append(ident)
        else:
            unresolved.append(ident)
        if before==after:
            status="stable" if before is not None else "still-unassigned"
        elif before is None:
            status="recovered"
            recovered.append(ident)
        elif after is None:status="newly-unassigned"
        else:status="changed-commune"
        stats[status]+=1
        if status!="stable":
            changed.append({"id":ident,"name":p.get("n"),"kind":p.get("c"),"rarity":m[ident],"before":before,"after":after,"matches":matches,"status":status})
    assigned={}
    for code,row in index.items():
        row["counts"]=list(map(len,row["ids"]))
        for tier,ids in enumerate(row["ids"]):
            for k in ids:
                assert k not in assigned and m[k]==LEVELS[tier]
                assigned[k]=code
    assert set(assigned).isdisjoint(unresolved)
    assert set(assigned)|set(unresolved)==set(prior)|prior_unassigned
    assert len(recovered)==stats["recovered"]
    geom_sha=sha_file(a.geometry)
    write(a.out/"territory-index-5m-candidate.json",{"schema":1,"status":"staging-not-live","rarity_sha256":RARITY,"geometry_sha256":geom_sha,"catalogue_versions":versions,"rarities":list(LEVELS),"territories":index,"unresolved_ids":unresolved,"activation_allowed":False})
    write(a.out/"boundary-differences.json",changed)
    witnesses={}
    for code in ("26049","38516","38185","28422","29232","33009","75101","69381","13201"):
        witnesses[code]={"before":old["territories"].get(code,{}).get("counts"),"after":index.get(code,{}).get("counts")}
    report={"status":"staging-not-live","geometry_source":"Etalab 2026 communes-5m.geojson.gz","geometry_sha256":geom_sha,"territory_count":len(index),"all_45_arrondissements":ARR<=set(index),"old_codes_missing":missing,"new_codes":extra,"invalid_geometry_codes":bad,"before_assigned":len(prior),"after_assigned":len(assigned),"before_unassigned":len(prior_unassigned),"after_unassigned":len(unresolved),"transitions":dict(stats),"witnesses":witnesses,"rarity_sha256":RARITY,"activation_allowed":False,"limitations":["5m generalized boundaries are not cadastral proof","No assignment without one unique covering polygon","No aliases or walking mask changes","App-owned-card geometry must be aligned before publication"]}
    write(a.out/"report.json",report);print(json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
