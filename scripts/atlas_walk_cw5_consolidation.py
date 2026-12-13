"""First consolidation gate: real CW5 codec on the accepted experimental
topology. Point attachments remain legacy; no release or discovery certification."""
import argparse,gzip,hashlib,json,pathlib,subprocess
import atlas_walk_partition as pack
import atlas_walk_national as national

def main(source,catalogue,fixtures,out,discovery=False,city_id="voves",compare=False):
    spec=json.loads(fixtures.read_text())
    with source.open("rb") as f:actual=hashlib.file_digest(f,"sha256").hexdigest()
    assert actual==spec["sourceSnapshotSha256"]
    revision=subprocess.check_output(["git","-C",str(catalogue),"rev-parse","HEAD"],text=True).strip()
    assert revision=="c5fe684ba97e2607b8fba6da49b236f182834879"
    national.ROOT=catalogue.resolve()
    city=next(c for c in spec["cities"] if c["id"]==city_id)
    keys=pack.request_keys(city["center"],12150)
    cache_path=out/"summit-terrain.json"
    terrain_cache=json.loads(cache_path.read_text()) if compare and cache_path.exists() else {} if compare else None
    result=pack.build(source,out,city_id,keys_override=keys,source_scope="pinned metropolitan input; local experimental packs only",source_sha256=actual,consolidated=True,discovery_witness=discovery,max_approaches=3 if compare else 1,reference_ids={r["id"] for r in city["rows"]} if compare else None,terrain_cache=terrain_cache)
    if compare:cache_path.write_text(json.dumps(terrain_cache,indent=2))
    assert result["report"]["graph_policy"]=="lot25-selected-experimental"
    assert result["report"]["raw_segments_stored"]>0
    witness_count=0;one_bytes=three_bytes=0;alternative_count=0
    for ident,row in result["packs"].items():
        with (out/row["file"]).open("rb") as f:
            assert hashlib.file_digest(f,"sha256").hexdigest()==row["sha256"]
            f.seek(0)
            assert hashlib.sha256(f.read(row["header_bytes"])).hexdigest()==row["header_sha256"]
            for block in row["blocks"].values():
                f.seek(row["header_bytes"]+block["offset"])
                assert hashlib.sha256(f.read(block["bytes"])).hexdigest()==block["sha256"]
            if discovery:
                block=row["blocks"]["places"];f.seek(row["header_bytes"]+block["offset"])
                places=json.loads(gzip.decompress(f.read(block["bytes"])))
                assert len(places)==block["count"]
                for place in places:
                    assert len(place)==(7 if compare else 6) and place[3] and place[4] and place[5]["rule"]=="discovery-witness-v1" and place[5]["sampledMeters"]>=20
                if compare:
                    for place in places:
                        assert len(place[6])<=2
                        for arr,dep,meta in place[6]:assert arr and dep and meta["rule"]=="discovery-witness-v1" and 20<=meta["sampledMeters"]<=25
                        alternative_count+=len(place[6])
                    one_bytes+=len(pack.gzip_json([p[:6] for p in places]));three_bytes+=block["bytes"]
                witness_count+=len(places)
    if discovery:assert witness_count>0
    if compare:
        print("CW5_WITNESS_WEIGHT",json.dumps({"city":city_id,"referenceRows":witness_count,"alternatives":alternative_count,"singlePlaceBlockBytes":one_bytes,"triplePlaceBlockBytes":three_bytes,"referenceSubsetOnly":True}),flush=True)
    print("CW5_WITNESS_PACK_ROWS",witness_count,flush=True)
    print("CW5_CONSOLIDATION_TOPOLOGY",json.dumps({"catalogueCommit":revision,**result["report"]}),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for arg in ("source","catalogue","fixtures","out"):p.add_argument("--"+arg,type=pathlib.Path,required=True)
    p.add_argument("--discovery",action="store_true")
    p.add_argument("--city",default="voves")
    p.add_argument("--compare",action="store_true")
    a=p.parse_args();main(a.source,a.catalogue,a.fixtures,a.out,a.discovery,a.city,a.compare)
