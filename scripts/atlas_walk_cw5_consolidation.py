"""First consolidation gate: real CW5 codec on the accepted experimental
topology. Point attachments remain legacy; no release or discovery certification."""
import argparse,hashlib,json,pathlib,subprocess
import atlas_walk_partition as pack
import atlas_walk_national as national

def main(source,catalogue,fixtures,out):
    spec=json.loads(fixtures.read_text())
    with source.open("rb") as f:actual=hashlib.file_digest(f,"sha256").hexdigest()
    assert actual==spec["sourceSnapshotSha256"]
    revision=subprocess.check_output(["git","-C",str(catalogue),"rev-parse","HEAD"],text=True).strip()
    assert revision=="c5fe684ba97e2607b8fba6da49b236f182834879"
    national.ROOT=catalogue.resolve()
    city=next(c for c in spec["cities"] if c["id"]=="voves")
    keys=pack.request_keys(city["center"],12150)
    result=pack.build(source,out,"voves",keys_override=keys,source_scope="pinned metropolitan input; local experimental packs only",source_sha256=actual,consolidated=True)
    assert result["report"]["graph_policy"]=="lot25-selected-experimental"
    assert result["report"]["raw_segments_stored"]>0
    for ident,row in result["packs"].items():
        with (out/row["file"]).open("rb") as f:
            assert hashlib.file_digest(f,"sha256").hexdigest()==row["sha256"]
            f.seek(0)
            assert hashlib.sha256(f.read(row["header_bytes"])).hexdigest()==row["header_sha256"]
            for block in row["blocks"].values():
                f.seek(row["header_bytes"]+block["offset"])
                assert hashlib.sha256(f.read(block["bytes"])).hexdigest()==block["sha256"]
    print("CW5_CONSOLIDATION_TOPOLOGY",json.dumps({"catalogueCommit":revision,**result["report"]}),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for arg in ("source","catalogue","fixtures","out"):p.add_argument("--"+arg,type=pathlib.Path,required=True)
    a=p.parse_args();main(a.source,a.catalogue,a.fixtures,a.out)
