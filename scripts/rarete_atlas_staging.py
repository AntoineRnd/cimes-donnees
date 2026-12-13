#!/usr/bin/env python3
"""A+ intermediate: immutable candidate assignments, duplicate review and territory index.
Read only public pinned catalogue snapshots and existing geometry; write staging only.
No OSM download, no automatic deduplication or production publication.
"""
import argparse, collections, csv, hashlib, json, math, pathlib, re, unicodedata
import h3
from shapely.geometry import Polygon, Point
from shapely import make_valid
from shapely.strtree import STRtree
from rarete_territoriale_simulation import L, named, summit, classify, promotion_evidence, distance, GEN_ALL

def digest(o):
    return hashlib.sha256(json.dumps(o,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
def write(path,o):
    path.write_text(json.dumps(o,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
def norm(s):
    return " ".join(re.sub(r"[^a-z0-9]+"," ",unicodedata.normalize("NFKD",s.casefold()).encode("ascii","ignore").decode()).split())
def load(root):
    entries={}; versions={}; repeats=0; conflicts=[]
    for f in sorted(root.glob("*/lieux/index.json")):
        j=json.loads(f.read_text()); versions[f.parent.parent.name]={"version":j["version"],"total":j["total"]}
    assert len(versions)==22, versions
    for f in sorted(root.glob("*/lieux/*.json")):
        if f.name=="index.json":continue
        for p in json.loads(f.read_text())["elements"]:
            k=p["id"]
            if k in entries:
                repeats+=1
                old=entries[k]
                if any(old.get(field)!=p.get(field) for field in ("n","c","lat","lon","wd","mh","sl")):
                    conflicts.append({"id":k,"first":old,"other":p})
                continue
            entries[k]=p
    return entries,versions,repeats,conflicts
def eligible(p):
    return named(p) and not p.get("ret") and not p.get("private") and p.get("access") not in ("private","no") and p.get("acc") not in ("private","no")
def geometry_tile(root,tile):
    result={}
    for folder in ("atlas-communes","atlas-arrondissements"):
        path=root/folder/(tile+".json")
        if not path.exists():continue
        for code,c in json.loads(path.read_text())["communes"].items():
            if code in ("75056","69123","13055"):continue
            parts=[]
            for poly in c["polygons"]:
                if poly and len(poly[0])>=4:
                    g=make_valid(Polygon(poly[0],poly[1:]))
                    if not g.is_empty:parts.append(g)
            if parts:result[code]=(c["name"],parts)
    return result
def territory(point,geoms):
    # Covers includes boundary; ambiguous points are explicitly unresolved.
    found=[code for code,(_,parts) in geoms.items() if any(g.covers(point) for g in parts)]
    return found[0] if len(found)==1 else None
def global_geometry(root):
    # The same polygon appears in several H3 tiles. Deduplicate identical parts,
    # then query a national spatial index independently of the H3 tile assignment.
    shapes=[];codes=[];seen=set()
    for folder in ("atlas-communes","atlas-arrondissements"):
        for f in sorted((root/folder).glob("*.json")):
            if f.name=="index.json":continue
            for code,c in json.loads(f.read_text())["communes"].items():
                if code in ("75056","69123","13055"):continue
                for poly in c["polygons"]:
                    k=(code,digest(poly))
                    if k in seen:continue
                    seen.add(k)
                    if not poly or len(poly[0])<4:continue
                    g=make_valid(Polygon(poly[0],poly[1:]))
                    if not g.is_empty:shapes.append(g);codes.append(code)
    return STRtree(shapes),shapes,codes
def global_matches(point,tree,codes):
    return sorted({codes[int(i)] for i in tree.query(point,predicate="covered_by")})
def duplicate_review(entries,mapping):
    by_q=collections.defaultdict(list); by_name=collections.defaultdict(list)
    for p in entries.values():
        if not named(p):continue
        if re.fullmatch(r"Q[0-9]+",str(p.get("wd",""))):by_q[p["wd"]].append(p)
        if not GEN_ALL.fullmatch(p["n"].strip()):
            k=norm(p["n"])
            if k:by_name[k].append(p)
    pairs={}
    def add(a,b,reason):
        key=tuple(sorted((a["id"],b["id"])))
        d=distance(a,(b["lat"],b["lon"]))
        if key not in pairs:
            pairs[key]={"a":key[0],"b":key[1],"metres":round(d*1000),"reasons":[]}
        pairs[key]["reasons"].append(reason)
    for group in by_q.values():
        # A reused QID across distant places is still review material, not proof.
        if len(group)>40:continue
        for i,p in enumerate(group):
            for q in group[i+1:]:add(p,q,"same-wikidata")
    for group in by_name.values():
        grid=collections.defaultdict(list)
        for p in group:
            y=math.floor(p["lat"]/.002);x=math.floor(p["lon"]/.003)
            for dy in (-1,0,1):
                for dx in (-1,0,1):
                    for q in grid[y+dy,x+dx]:
                        if distance(p,(q["lat"],q["lon"]))<=.150:add(p,q,"same-name-within-150m")
            grid[y,x].append(p)
    rows=[]
    for k,item in sorted(pairs.items()):
        a,b=(entries[i] for i in k)
        rows.append({**item,"name_a":a["n"],"name_b":b["n"],"kind_a":a.get("c"),"kind_b":b.get("c"),"wd_a":a.get("wd"),"wd_b":b.get("wd"),"rarity_a":mapping[a["id"]],"rarity_b":mapping[b["id"]]})
    return rows, {k:len(v) for k,v in by_q.items() if len(v)>40}
def tests():
    a={"id":"a","n":"Mont Jalla","c":"sommet","lat":45.2,"lon":5.7}
    b={**a,"id":"b","lon":5.7001}
    c={**a,"id":"c","lon":6.2}
    rows,_=duplicate_review({p["id"]:p for p in (a,b,c)},{"a":"remarquable","b":"classique","c":"remarquable"})
    assert len(rows)==1 and rows[0]["a"]=="a"
    assert territory(Point(1,1),{"a":("A",[Polygon([(0,0),(2,0),(2,2),(0,2)])])})=="a"
    assert territory(Point(1,1),{}) is None
    assert not eligible({**a,"acc":"private"})
    polys=[Polygon([(0,0),(2,0),(2,2),(0,2)]),Polygon([(2,0),(4,0),(4,2),(2,2)])]
    tree=STRtree(polys)
    assert global_matches(Point(1,1),tree,["a","b"])==["a"]
    assert global_matches(Point(2,1),tree,["a","b"])==["a","b"]
    assert global_matches(Point(5,1),tree,["a","b"])==[]
def main():
    tests()
    ap=argparse.ArgumentParser();ap.add_argument("--source",type=pathlib.Path,default=pathlib.Path("enrichi"));ap.add_argument("--live",required=True,type=pathlib.Path);ap.add_argument("--out",required=True,type=pathlib.Path);a=ap.parse_args()
    for src in (a.source,a.live):assert not a.out.resolve().is_relative_to(src.resolve())
    a.out.mkdir(parents=True,exist_ok=True)
    source,versions,repeats,conflicts=load(a.source)
    live,live_versions,live_repeats,live_conflicts=load(a.live)
    baseline=json.loads((a.source/"rarete/rarete-par-lieu-corrigee.json").read_text())
    assert digest(baseline)=="a791d77f1e0999fad00aa5ffd632ef030ca6880b457f1b5940d42c38fbf1702a"
    assert set(baseline)=={k for k,p in source.items() if named(p)}
    mapping={k:L[classify(p,L.index(baseline[k]))[5]] for k,p in source.items() if k in baseline}
    assert collections.Counter(mapping.values())=={"classique":124193,"remarquable":43759,"exceptionnelle":13789}
    assert all(L.index(mapping[k])>=L.index(v) for k,v in baseline.items())
    assert all(mapping[k]!="classique" for k,p in source.items() if summit(p))
    sha=digest(mapping);write(a.out/"candidate-rarity.json",mapping)
    duplicates,oversize=duplicate_review(source,mapping)
    write(a.out/"duplicate-review.json",{"pairs":duplicates,"oversize_wikidata_groups":oversize})
    promotions=[]
    for k,p in source.items():
        if k not in baseline:continue
        if mapping[k]=="exceptionnelle" and baseline[k]!="exceptionnelle":
            promotions.append({"id":k,"name":p["n"],"category":p.get("c"),"old":baseline[k],"mh":p.get("mh",0),"sl":p.get("sl",0),"acc":p.get("acc"),"wd":p.get("wd"),"evidence":promotion_evidence(p,1)})
    write(a.out/"exceptional-promotions-review.json",promotions)
    # Index the exact same named, eligible IDs. Include empty communes and arrondissements.
    index={}
    for folder in ("atlas-communes","atlas-arrondissements"):
        for f in sorted((a.source/folder).glob("*.json")):
            if f.name=="index.json":continue
            for code,c in json.loads(f.read_text())["communes"].items():
                if code not in ("75056","69123","13055"):index.setdefault(code,{"name":c["name"],"ids":[[],[],[]]})
    points=collections.defaultdict(list); excluded=[]; unresolved=[]
    for k,p in source.items():
        if not eligible(p):excluded.append(k);continue
        points[h3.latlng_to_cell(p["lat"],p["lon"],5)].append(p)
    for tile,items in sorted(points.items()):
        geoms=geometry_tile(a.source,tile)
        for p in items:
            k=p["id"];code=territory(Point(p["lon"],p["lat"]),geoms)
            if code is None:unresolved.append(k);continue
            index[code]["ids"][L.index(mapping[k])].append(k)
    # Recheck missing H3 assignments with a complete spatial index. Never snap to
    # a nearby commune or guess at ambiguous borders. Distances are diagnostic only.
    tree,shapes,codes=global_geometry(a.source)
    initial_unresolved=len(unresolved);remaining=[];recovered=[];review=[]
    for k in unresolved:
        p=source[k];point=Point(p["lon"],p["lat"]);matches=global_matches(point,tree,codes)
        if len(matches)==1:
            index[matches[0]]["ids"][L.index(mapping[k])].append(k)
            recovered.append(k)
            continue
        remaining.append(k)
        if matches:
            review.append({"id":k,"name":p["n"],"category":p.get("c"),"rarity":mapping[k],"reason":"overlap-or-boundary","codes":matches})
        else:
            i=int(tree.nearest(point));g=shapes[i]
            from shapely.ops import nearest_points
            near=nearest_points(point,g)[1]
            metres=round(distance(p,(near.y,near.x))*1000)
            review.append({"id":k,"name":p["n"],"category":p.get("c"),"rarity":mapping[k],"reason":"outside-contours","nearest_code":codes[i],"approx_metres":metres})
    unresolved=remaining
    write(a.out/"territory-boundary-review.json",{"initial_unresolved":initial_unresolved,"recovered_ids":recovered,"remaining":review})
    # Audit every assigned ID against the national index as well, not just failures.
    mismatch=[]
    for code,c in index.items():
        for ids in c["ids"]:
            for k in ids:
                p=source[k];matches=global_matches(Point(p["lon"],p["lat"]),tree,codes)
                if matches!=[code]:mismatch.append({"id":k,"assigned":code,"matches":matches})
    # Resolve differences only when the independent national geometry finds a
    # unique exact match. Otherwise withhold the ID, rather than count it twice
    # or force it into the first municipality.
    for row in mismatch:
        k=row["id"];i=L.index(mapping[k])
        index[row["assigned"]]["ids"][i].remove(k)
        if len(row["matches"])==1:
            index[row["matches"][0]]["ids"][i].append(k)
            row["resolution"]="reassigned-unique"
        else:
            unresolved.append(k)
            row["resolution"]="withheld-ambiguous"
    write(a.out/"territory-assignment-mismatches.json",mismatch)
    assigned=set()
    for code,c in index.items():
        for i,ids in enumerate(c["ids"]):
            ids.sort()
            for k in ids:
                assert k not in assigned and mapping[k]==L[i]
                p=source[k]
                assert global_matches(Point(p["lon"],p["lat"]),tree,codes)==[code],k
                assigned.add(k)
        c["counts"]=[len(ids) for ids in c["ids"]]
    assert len(assigned)+len(excluded)+len(unresolved)==len(source)
    assert assigned.isdisjoint(unresolved) and assigned.isdisjoint(excluded)
    write(a.out/"territory-index-candidate.json",{"schema":1,"status":"staging-not-live","rarity_sha256":sha,"catalogue_versions":versions,"rarities":L,"territories":index,"unresolved_ids":sorted(unresolved)})
    overlap=set(source)&set(live)
    changed=[k for k in sorted(overlap) if any(source[k].get(f)!=live[k].get(f) for f in ("n","c","lat","lon","wd","mh","sl","acc","unnamed"))]
    write(a.out/"live-diff.json",{"only_enriched":sorted(set(source)-set(live)),"only_live":sorted(set(live)-set(source)),"changed":changed,"same_id_conflicts_enriched":conflicts,"same_id_conflicts_live":live_conflicts})
    # Separate actual identity/coordinate changes from enrichment metadata.
    fields=("n","c","lat","lon","wd","mh","sl","acc","unnamed")
    changes_by_field={field:sum(source[k].get(field)!=live[k].get(field) for k in overlap) for field in fields}
    metadata_only=sum(all(source[k].get(field)==live[k].get(field) for field in ("n","c","lat","lon","unnamed")) for k in changed)
    removed=[]
    for k in sorted(set(live)-set(source)):
        p=live[k]
        removed.append({"id":k,"name":p.get("n"),"kind":p.get("c"),"wd":p.get("wd"),"lat":p["lat"],"lon":p["lon"],"status":"requires-explicit-retirement-or-migration"})
    write(a.out/"live-missing-review.json",removed)
    # Diagnostic candidate matches only, not automatic ID migration.
    qids=collections.defaultdict(list);names=collections.defaultdict(list)
    for p in source.values():
        if p.get("wd"):qids[p["wd"]].append(p)
        if named(p):names[norm(p["n"])].append(p)
    for row in removed:
        p=live[row["id"]];candidates={}
        for q in qids.get(p.get("wd"),[]):
            d=distance(p,(q["lat"],q["lon"]))
            if d<=.250:candidates[q["id"]]={"id":q["id"],"name":q.get("n"),"distance_m":round(d*1000),"reason":"same-qid-nearby"}
        if named(p):
            for q in names.get(norm(p["n"]),[]):
                d=distance(p,(q["lat"],q["lon"]))
                if d<=.100 and p.get("c")==q.get("c"):
                    candidates.setdefault(q["id"],{"id":q["id"],"name":q.get("n"),"distance_m":round(d*1000),"reason":"same-name-kind-nearby"})
        row["candidates"]=sorted(candidates.values(),key=lambda x:(x["distance_m"],x["id"]))
    write(a.out/"live-missing-review.json",removed)
    # Produce a versioned, bounded, read-only delivery candidate.
    # No aliases are activated: even a unique match is only a review suggestion.
    package=a.out/"delivery-candidate";package.mkdir(exist_ok=True)
    retained={r["id"]:{"place":live[r["id"]],"status":"legacy-review","candidates":r["candidates"]} for r in removed}
    assert set(retained)==set(live)-set(source)
    assert set(retained).isdisjoint(source)
    assert set(live)<=set(source)|set(retained)
    write(package/"legacy-retention.json",retained)
    geometry_digest=digest({code:{"name":c["name"],"ids":c["ids"]} for code,c in index.items()})
    release=digest({"rarity":sha,"catalogue_versions":versions,"territories":geometry_digest,"legacy":digest(retained)})
    territory_dir=package/"territories";territory_dir.mkdir(exist_ok=True)
    # Store only one territory per entry; bucket by first two code characters.
    # Version fields are identical in all shards, so mixed snapshots fail closed.
    buckets=collections.defaultdict(dict)
    for code,c in sorted(index.items()):
        buckets[code[:2]][code]={"ids":c["ids"],"counts":c["counts"]}
    shard_meta={}
    for prefix,items in sorted(buckets.items()):
        payload={"schema":1,"release":release,"rarity_sha256":sha,"territories":items}
        write(territory_dir/(prefix+".json"),payload)
        shard_meta[prefix]={"territories":len(items),"sha256":digest(payload),"bytes":(territory_dir/(prefix+".json")).stat().st_size}
    # Re-read delivery shards and prove exact parity, not merely total counts.
    seen_ids=set();seen_codes=set()
    for prefix,meta in shard_meta.items():
        data=json.loads((territory_dir/(prefix+".json")).read_text())
        assert digest(data)==meta["sha256"] and data["release"]==release
        for code,c in data["territories"].items():
            assert code not in seen_codes and c["ids"]==index[code]["ids"]
            seen_codes.add(code)
            assert c["counts"]==list(map(len,c["ids"]))
            for tier,ids in enumerate(c["ids"]):
                for ident in ids:
                    assert ident not in seen_ids and mapping[ident]==L[tier]
                    seen_ids.add(ident)
    assert seen_ids==assigned and seen_codes==set(index)
    write(package/"manifest.json",{"schema":1,"status":"staging-not-live","release":release,"rarity_sha256":sha,"catalogue_versions":versions,"geometry_index_sha256":geometry_digest,"legacy_sha256":digest(retained),"legacy_count":len(retained),"unresolved_count":len(unresolved),"territory_shards":shard_meta,"rarities":list(L),"activation_allowed":False,"blockers":["legacy identity review","duplicate review","live catalogue and rarity version alignment","territorial boundary review"]})
    witnesses={code:{"name":index[code]["name"],"counts":index[code]["counts"]} for code in ("38516","38185","75001","69123","29232","33009","28422","26049") if code in index}
    report={"status":"staging-not-live","rarity_sha256":sha,"rarity_counts":dict(collections.Counter(mapping.values())),"duplicate_pairs":len(duplicates),"duplicate_rarity_disagreement":sum(x["rarity_a"]!=x["rarity_b"] for x in duplicates),"oversize_qid_groups":len(oversize),"promotions_by_evidence":dict(collections.Counter(p["evidence"] for p in promotions)),"classified_mh_by_category":dict(collections.Counter(p["category"] for p in promotions if p["evidence"]=="monument-historique-classe")),"territories":len(index),"assigned":len(assigned),"excluded":len(excluded),"unresolved":len(unresolved),"territory_witnesses":witnesses,"catalogue_comparison":{"enriched":len(source),"live":len(live),"only_enriched":len(set(source)-set(live)),"only_live":len(set(live)-set(source)),"changed":len(changed),"same_id_conflicts_enriched":len(conflicts),"same_id_conflicts_live":len(live_conflicts)},"limitations":["Potential duplicates are reviewed, never automatically merged. No local rarity quotas.","Territorial polygons are the existing simplified administrative contours; ambiguous points are not counted.","Catalogue inventory is not pedestrian access certification; explicit private/no excluded.","Enriched and live catalogue reconciliation is required before publication. No app or live data change."]}
    report["geometry_audit"]={"initial_unresolved":initial_unresolved,"recovered_by_global_index":len(recovered),"remaining":len(unresolved),"assigned_global_mismatches_before_correction":len(mismatch),"assigned_global_mismatches_after_correction":0,"mismatch_resolutions":dict(collections.Counter(r["resolution"] for r in mismatch)),"reasons":dict(collections.Counter(r["reason"] for r in review)),"outside_distance_bands":dict(collections.Counter("0-100m" if r["approx_metres"]<=100 else "100-500m" if r["approx_metres"]<=500 else "500m-5km" if r["approx_metres"]<=5000 else ">5km" for r in review if r["reason"]=="outside-contours"))}
    report["duplicate_audit"]={"both_same_qid_and_name_near":sum(len(r["reasons"])==2 for r in duplicates),"same_qid_within_150m":sum("same-wikidata" in r["reasons"] and r["metres"]<=150 for r in duplicates),"different_qid_same_name_near":sum(bool(r["wd_a"] and r["wd_b"] and r["wd_a"]!=r["wd_b"] and "same-name-within-150m" in r["reasons"]) for r in duplicates),"witness_pairs":[r for r in duplicates if any(n in (r["name_a"],r["name_b"]) for n in ("Tour Eiffel","Mont Saint-Michel","Tour Perret","Dune du Pilat","Mont Rachais"))]}
    report["classified_mh_evidence"]={"no_wikipedia_languages":sum(p["evidence"]=="monument-historique-classe" and not p["sl"] for p in promotions),"access_uncertain":sum(p["evidence"]=="monument-historique-classe" and p["acc"]=="?" for p in promotions)}
    report["catalogue_comparison"]["changed_by_field"]=changes_by_field
    report["catalogue_comparison"]["metadata_only_changed"]=metadata_only
    report["catalogue_comparison"]["missing_live_candidate_counts"]=dict(collections.Counter("none" if not p["candidates"] else "one" if len(p["candidates"])==1 else "multiple" for p in removed))
    # Keep every named source ID in candidate mapping; unresolved migration
    # candidates and retired IDs never disappear from an earned player's inventory.
    report["delivery_candidate"]={"release":release,"territory_shards":len(shard_meta),"largest_shard_bytes":max(m["bytes"] for m in shard_meta.values()),"retained_legacy_ids":len(retained),"active_aliases":0,"shard_parity":True,"activation_allowed":False}
    write(a.out/"report.json",report)
    print(json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
