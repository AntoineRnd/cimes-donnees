"""Seven public 12 km windows: compare independent national packs with a joint rebuild.
Not a national certificate, and no publication. Missing owners are never assumed empty.
"""
import argparse,json,pathlib,shutil,subprocess
import atlas_walk_partition as cw5
import atlas_walk_national as catalogue
import atlas_walk_cw5_metropole as metro
import atlas_walk_cw5_stage_release as release
import atlas_walk_cw5_overnight as overnight

VERSION="1ab0edbba4a273474e9c47a00c14f5e1a5f52861ce186adc88d84526c1721019"
ROOT_SHA="9edb2eae82736b1c1f5208e9ced800f1dc077246cb7859accd12af7c2d9e3faa"

def main():
    p=argparse.ArgumentParser()
    for arg in ("source","boundary","catalogue","staged","out"):p.add_argument("--"+arg,type=pathlib.Path,required=True)
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    root=a.staged/"cw5"/VERSION
    index_path=root/"index.json"
    assert release.sha(index_path)==ROOT_SHA
    index=json.loads(index_path.read_text())
    assert (index["schema"],index["status"],index["source_sha256"],index["catalogue_commit"],index["boundary_sha256"],index["missing_inventory_count"])==(5,"staged-not-live",overnight.SOURCE_SHA,overnight.CATALOGUE_SHA,overnight.BOUNDARY_SHA,0)
    assert release.sha(a.source)==overnight.SOURCE_SHA and release.sha(a.boundary)==overnight.BOUNDARY_SHA
    catalogue.ROOT=a.catalogue.resolve()
    assert subprocess.check_output(["git","-C",str(catalogue.ROOT),"rev-parse","HEAD"],text=True).strip()==overnight.CATALOGUE_SHA
    inv=metro.inventory(a.boundary)
    assert set(index["packs"])==set(inv["packs"]) and len(index["packs"])==1594
    cw5.selftest()
    report={"status":"running-not-live","version":VERSION,"index_sha256":ROOT_SHA,"radius_m":12000,"margin_m":150,"national_certificate":False,"published":False,"cities":{}}
    def save():
        (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    save()
    for city,(_,center) in catalogue.BENCHMARKS.items():
        keys=cw5.request_keys(center,12150)
        ids={cw5.name(k) for k in keys}
        present=ids&set(index["packs"])
        missing=ids-present
        assert present
        rows={}
        for ident in sorted(present):
            side=root/(ident+".json")
            record=index["packs"][ident]
            assert side.stat().st_size==record["manifest_bytes"] and release.sha(side)==record["manifest_sha256"]
            row=json.loads(side.read_text())
            assert row["id"]==ident and row["source_sha256"]==overnight.SOURCE_SHA and row["catalogue_commit"]==overnight.CATALOGUE_SHA
            assert row["sha256"]==record["sha256"] and row["header_sha256"]==record["header_sha256"]
            head=release.check_pack(root/(ident+".cwp"),row)
            assert head["id"]==ident and head["bounds"]==inv["packs"][ident]["bounds"]
            rows[ident]=row
        target=a.out/"joint"
        rebuilt=cw5.build(a.source,target,city,keys_override={metro.parse_id(i) for i in present},source_scope="pinned national joint rebuild",source_sha256=overnight.SOURCE_SHA)
        differences={}
        for ident,row in rows.items():
            other=rebuilt["packs"][ident]
            if other["sha256"]!=row["sha256"]:
                differences[ident]=sorted(k for k in set(row["blocks"])|set(other["blocks"]) if row["blocks"].get(k)!=other["blocks"].get(k))
        report["cities"][city]={"center":center,"requested_owners":sorted(ids),"missing_inventory_owners":sorted(missing),"identical_packs":len(rows)-len(differences),"different_packs":differences,"whole_pack_bytes":sum(row["bytes"] for row in rows.values()),"link_count":sum(row["blocks"]["links"]["count"] for row in rows.values()),"place_count":sum(row["blocks"]["places"]["count"] for row in rows.values()),"access_cells":sum(row["blocks"]["access"]["count"] for row in rows.values()),"joint_parity":not differences,"complete_window":not missing and not differences}
        save()
        print(city,json.dumps(report["cities"][city]),flush=True)
        shutil.rmtree(target)
    report["status"]="seven-window-parity-not-live" if all(x["joint_parity"] for x in report["cities"].values()) else "joint-parity-mismatch-not-live"
    save()
    assert all(x["joint_parity"] for x in report["cities"].values()),"Owner joint-build mismatch; inspect report before proceeding"
if __name__=="__main__":main()
