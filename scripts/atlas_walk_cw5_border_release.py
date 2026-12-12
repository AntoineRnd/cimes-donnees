"""Build the border-qualified immutable candidate; never publish or certify."""
import argparse, collections, hashlib, json, math, pathlib, re
from shapely.geometry import shape, box, Point
from shapely.ops import unary_union
from shapely.prepared import prep
from atlas_walk_cw5_stage_release import sha, json_bytes, check_pack

VERSION="1ab0edbba4a273474e9c47a00c14f5e1a5f52861ce186adc88d84526c1721019"
ROOT="9edb2eae82736b1c1f5208e9ced800f1dc077246cb7859accd12af7c2d9e3faa"
SOURCE="bafdc4bc0c4fe7e33a9bc80ac8e55bdc075d84a3ae45624fbaae08da12ffd05a"
BOUNDARY="a3f170b6c2dd8918ea0c0e34f5a8fda2b774ad4001fcb1b448d85ec9dd6f991b"
CATALOGUE="c5fe684ba97e2607b8fba6da49b236f182834879"
def bounds(ident):
    assert re.fullmatch(r"s-?\d{1,4}_-?\d{1,4}",ident)
    y,x=map(int,ident[1:].split("_"))
    return [y/4,x/4,(y+1)/4,(x+1)/4]

def main():
    p=argparse.ArgumentParser()
    for arg in ("release","border","boundary"):
        p.add_argument("--"+arg,type=pathlib.Path,required=True)
    a=p.parse_args()
    root=a.release/"cw5"/VERSION
    index_path=root/"index.json"
    assert sha(index_path)==ROOT and sha(a.boundary)==BOUNDARY
    index=json.loads(index_path.read_text())
    assert (index["schema"],index["status"],index["source_sha256"],index["boundary_sha256"],index["catalogue_commit"],index["missing_inventory_count"],index["empty"],len(index["packs"]))==(5,"staged-not-live",SOURCE,BOUNDARY,CATALOGUE,0,[],1594)
    report_path=a.border/"report.json"
    proof=json.loads(report_path.read_text())
    assert (proof["status"],proof["index_sha256"],proof["version"],proof["source_sha256"],proof["boundary_sha256"],proof["target_count"],proof["affected_samples"])==("boundary-owners-qualified-not-live",ROOT,VERSION,SOURCE,BOUNDARY,136,787)
    assert proof["published"] is False and proof["national_certificate"] is False and not proof["remaining"] and not proof["positive_area_inventory_gaps"] and not proof["nonempty_owners"]
    targets=set(proof["targets"])
    assert len(targets)==136 and targets==set(proof["owners"])==set(proof["payload_free_owners"]) and not targets.intersection(index["packs"])
    for ident,row in proof["owners"].items():
        folder=a.border/"owners"/ident
        manifest=json.loads((folder/"manifest.json").read_text())
        assert (manifest["status"],manifest["source_sha256"],manifest["boundary_sha256"],manifest["catalogue_commit"])==("staged-not-live",SOURCE,BOUNDARY,CATALOGUE)
        assert set(manifest["packs"])=={ident}
        pack=manifest["packs"][ident]
        assert pack["file"]==ident+".cwp" and pack["bounds"]==bounds(ident)
        h=check_pack(folder/pack["file"],pack)
        assert h["id"]==ident and h["bounds"]==bounds(ident) and h["schema"]==5
        assert pack["sha256"]==row["sha256"] and pack["bytes"]==row["bytes"]
        assert all(b["count"]==0 for b in h["blocks"].values())
        assert all(row[k]==0 for k in ("links","places","access_cells","owned_segments"))
    j=json.loads(a.boundary.read_text())
    g=unary_union([shape(f["geometry"]) for f in j["features"] if f.get("geometry")]) if j["type"]=="FeatureCollection" else shape(j["geometry"] if j["type"]=="Feature" else j)
    g=g.intersection(box(-6,41,10,52))
    assert not g.is_empty and g.is_valid
    prepared=prep(g);w,s,e,n=g.bounds
    dy=12150/110540;dx=12150/(111000*math.cos(math.radians(max(abs(s),abs(n)))))
    base=set(index["packs"])
    required={f"s{y}_{x}" for y in range(math.floor((s-dy)*4),math.floor((n+dy)*4)+1) for x in range(math.floor((w-dx)*4),math.floor((e+dx)*4)+1) if prepared.intersects(box(x/4-dx-1e-10,y/4-dy-1e-10,(x+1)/4+dx+1e-10,(y+1)/4+dy+1e-10))}
    assert required-base==targets
    assert all(g.intersection(box(b[1],b[0],b[3],b[2])).area==0 for b in map(bounds,targets))
    metrics={}
    for ident,row in index["packs"].items():
        side=root/(ident+".json")
        assert side.stat().st_size==row["manifest_bytes"] and sha(side)==row["manifest_sha256"]
        manifest=json.loads(side.read_text())
        assert manifest["file"]==ident+".cwp" and manifest["id"]==ident and manifest["bounds"]==bounds(ident)
        assert manifest["source_sha256"]==SOURCE and manifest["catalogue_commit"]==CATALOGUE
        assert all(manifest[k]==row[k] for k in ("bytes","header_bytes","sha256","header_sha256"))
        h=check_pack(root/manifest["file"],manifest)
        assert h["id"]==ident and h["bounds"]==bounds(ident)
        links=h["blocks"]["links"]
        metrics[ident]=(links["count"],links["bytes"]+row["header_bytes"]+row["manifest_bytes"])
    counts=collections.Counter();max_links=0;max_bytes=0
    for yi in range(math.ceil(s*20),math.floor(n*20)+1):
        for xi in range(math.ceil(w*20),math.floor(e*20)+1):
            lat,lon=yi/20,xi/20
            if not prepared.covers(Point(lon,lat)):continue
            local_dx=12150/(111000*max(.08,math.cos(math.radians(lat))))
            ids={f"s{y}_{x}" for y in range(math.floor((lat-dy)*4),math.floor((lat+dy)*4)+1) for x in range(math.floor((lon-local_dx)*4),math.floor((lon+local_dx)*4)+1)}
            counts["sampled"]+=1
            if ids-(base|targets):counts["missing"]+=1;continue
            if ids&targets:counts["resolved_border_samples"]+=1
            links=sum(metrics[i][0] for i in ids&base)
            size=sum(metrics[i][1] for i in ids&base)
            max_links=max(max_links,links);max_bytes=max(max_bytes,size)
            if links>1200000 or size>24000000:counts["over_budget"]+=1
            else:counts["structural_budget_pass"]+=1
    assert counts=={"sampled":36845,"resolved_border_samples":787,"structural_budget_pass":36845},counts
    proof_sha=sha(report_path)
    index.update(empty=sorted(targets),base_index_sha256=ROOT,empty_proof_sha256=proof_sha)
    data=json_bytes(index);assert len(data)<=1000000
    version=hashlib.sha256(json_bytes([VERSION,ROOT,proof_sha,sorted(targets)])).hexdigest()
    dest=root.parent/version
    assert not dest.exists()
    root.rename(dest)
    (dest/"index.json").write_bytes(data)
    expected={"index.json"}|{i+suffix for i in base for suffix in (".json",".cwp")}
    assert {p.name for p in dest.iterdir()}==expected
    (a.release/"boundary-proof.json").write_bytes(report_path.read_bytes())
    result={"status":"border-qualified-staged-not-live","version":version,"index_sha256":sha(dest/"index.json"),"base_index_sha256":ROOT,"empty_proof_sha256":proof_sha,"pack_count":len(base),"empty_owner_count":len(targets),"object_count":len(expected),"stored_bytes":sum(p.stat().st_size for p in dest.iterdir()),"sample_counts":dict(counts),"max_links":max_links,"max_minimum_read_bytes":max_bytes,"certificate_12km":False,"published":False,"limitations":"Structural and minimum read budget only; client support for explicit empty owners, route/snap and device validation still required."}
    (a.release/"report.json").write_bytes(json_bytes(result))
    print(json.dumps(result,indent=2))
if __name__=="__main__":main()
