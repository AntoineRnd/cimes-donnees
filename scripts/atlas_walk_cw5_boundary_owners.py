"""Qualify extra owners needed near the exact metropolitan extract boundary.
Geometric exclusion alone is NOT evidence that an OSM owner has no payload.
No existing pack is replaced; no live root or certification is produced.
"""
import argparse,collections,json,math,pathlib,shutil,subprocess
from shapely.geometry import box,Point
from shapely.prepared import prep
import atlas_walk_partition as cw5
import atlas_walk_cw5_metropole as metro
import atlas_walk_cw5_fast_stage as fast
import atlas_walk_cw5_sparse_recovery as sparse
import atlas_walk_cw5_overnight as overnight
import atlas_walk_national as catalogue

ROOT="9edb2eae82736b1c1f5208e9ced800f1dc077246cb7859accd12af7c2d9e3faa"
VERSION="1ab0edbba4a273474e9c47a00c14f5e1a5f52861ce186adc88d84526c1721019"

def needed(g,inventory):
    # Conservative continuous envelope, not merely the 0.05 degree samples.
    w,s,e,n=g.bounds
    dy=12150/110540
    dx=12150/(111000*math.cos(math.radians(max(abs(s),abs(n)))))
    prepared=prep(g)
    return {cw5.name((y,x)) for y in range(math.floor((s-dy)*4),math.floor((n+dy)*4)+1)
            for x in range(math.floor((w-dx)*4),math.floor((e+dx)*4)+1)
            if cw5.name((y,x)) not in inventory and
            prepared.intersects(box(x/4-dx-1e-10,y/4-dy-1e-10,(x+1)/4+dx+1e-10,(y+1)/4+dy+1e-10))}

def main():
    p=argparse.ArgumentParser()
    for arg in ("source","boundary","catalogue","audit","out"):
        p.add_argument("--"+arg,type=pathlib.Path,required=True)
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    report={"status":"running-not-live","index_sha256":ROOT,"version":VERSION,
            "source_sha256":overnight.SOURCE_SHA,"boundary_sha256":overnight.BOUNDARY_SHA,
            "national_certificate":False,"published":False,"owners":{}}
    def save():
        (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    save()
    assert fast.digest(a.source)==overnight.SOURCE_SHA and fast.digest(a.boundary)==overnight.BOUNDARY_SHA
    catalogue.ROOT=a.catalogue.resolve()
    assert subprocess.check_output(["git","-C",str(catalogue.ROOT),"rev-parse","HEAD"],text=True).strip()==overnight.CATALOGUE_SHA
    f=json.loads((a.audit/"format.json").read_text())
    windows=json.loads((a.audit/"windows.json").read_text())
    assert f["index_sha256"]==ROOT and f["version"]==VERSION and f["pack_count"]==1594 and not f["client_format_violations"]
    assert windows["counts"]=={"sampled":36845,"structural_budget_pass":36058,"missing_window_owner":787}
    inv=metro.inventory(a.boundary)
    assert inv["pack_count"]==1594
    g=metro.geometry(a.boundary); targets=needed(g,inv["packs"])
    assert targets and not targets.intersection(inv["packs"])
    prepared=prep(g);w,s,e,n=g.bounds
    # The inventory begins at floor(min_coordinate*4). At an exact grid
    # boundary the adjacent lower cell can touch the polygon without being
    # enumerated. Such a cell still requires source qualification, not an
    # assumption of emptiness. Reject positive-area inventory gaps explicitly.
    touches=[]; exterior=[]; interior_gaps=[]
    for ident in sorted(targets):
        y,x=metro.parse_id(ident)
        cell=box(x/4,y/4,(x+1)/4,(y+1)/4)
        if not prepared.intersects(cell):
            exterior.append(ident)
        elif g.intersection(cell).area==0:
            touches.append(ident)
        else:
            interior_gaps.append(ident)
    report.update({"exterior_owners":exterior,"boundary_touch_owners":touches,
                   "positive_area_inventory_gaps":interior_gaps})
    save()
    assert not interior_gaps, "Positive-area inventory gaps: "+str(interior_gaps)
    # A synthetic exact-grid corner must be a touch, never an interior gap.
    assert box(0,0,.25,.25).intersection(box(-.25,0,0,.25)).area==0
    inventory_ids=set(inv["packs"])
    sampled=set();affected=0
    for yi in range(math.ceil(s*20),math.floor(n*20)+1):
        for xi in range(math.ceil(w*20),math.floor(e*20)+1):
            lat,lon=yi/20,xi/20
            if not prepared.covers(Point(lon,lat)):continue
            missing={cw5.name(k) for k in cw5.request_keys((lat,lon),12150)}-inventory_ids
            if missing:
                affected+=1;sampled.update(missing)
    assert affected==787 and sampled<=targets
    report.update({"target_count":len(targets),"sampled_missing_owners":len(sampled),"affected_samples":affected,
                   "targets":sorted(targets),"remaining":sorted(targets)})
    save();print("Boundary targets:",len(targets),"of which sampled:",len(sampled),flush=True)
    sparse.selftest();sparse.ensure_adapter()
    extended={"boundary_sha256":overnight.BOUNDARY_SHA,"packs":{**inv["packs"],**{i:{"bounds":cw5.bounds(metro.parse_id(i))} for i in targets}}}
    # Reuse the qualified grouped preprocessing, retaining exact original owner assignment.
    work=a.out.parent/"cw5-border-work";work.mkdir(exist_ok=False)
    filtered=work/"highways.pbf";fast.filter_highways(a.source,filtered)
    lots=collections.defaultdict(list)
    for ident in sorted(targets):
        y,x=metro.parse_id(ident);lots[y//4,x//4].append(ident)
    checked=set()
    try:
        for lot,ids in sorted(lots.items()):
            overnight.check_disk(work)
            crop=fast.extract_groups(filtered,{"lot":[metro.parse_id(i) for i in ids]},work/"crop")["lot"]
            for ident in ids:
                target=a.out/"owners"/ident
                result=sparse.stage_sparse(crop,ident,target,extended)
                # Independent full-source rebuild of first example of each observed class.
                kind=result["classification"]
                if kind not in checked:
                    direct=sparse.stage_sparse(a.source,ident,work/"direct"/ident,extended)
                    assert direct==result,"Boundary direct parity mismatch: "+ident
                    checked.add(kind);shutil.rmtree(work/"direct")
                report["owners"][ident]=result
                report["remaining"]=sorted(targets-set(report["owners"]))
                save()
            shutil.rmtree(crop.parent)
        assert set(report["owners"])==targets
        report["payload_free_owners"]=sorted(i for i,r in report["owners"].items() if not (r["links"] or r["places"] or r["access_cells"] or r["owned_segments"]))
        report["nonempty_owners"]=sorted(targets-set(report["payload_free_owners"]))
        report["classification_counts"]=dict(collections.Counter(r["classification"] for r in report["owners"].values()))
        report["status"]="boundary-owners-qualified-not-live"
    except Exception:
        report["status"]="failed-not-live";raise
    finally:
        save()
        print(json.dumps({k:v for k,v in report.items() if k not in ("owners","targets","remaining")},indent=2),flush=True)

if __name__=="__main__":main()
