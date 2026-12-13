"""Check deterministic owner payloads across independent extraction boundaries.
Real source, identical owner inventory and accepted topology. No catalogue
attachments in this test: witness and reader parity are separate gates."""
import argparse,gzip,json,pathlib,subprocess
import atlas_walk_partition as pack
import atlas_walk_national as national
from atlas_walk_cw5_terrain_r2 import sha
def compare(source,catalogue,out,source_sha):
    assert sha(source)==source_sha
    national.ROOT=catalogue.resolve()
    # Preselected rural and urban border pairs, not selected from outcomes.
    pairs=[("voves",[(193,6),(193,7)]),("paris",[(195,9),(195,10)]),("grenoble",[(180,22),(180,23)])]
    reports=[]
    for city,keys in pairs:
        common=dict(source_scope="border parity only; not live",source_sha256=source_sha,consolidated=True,reference_ids=set())
        union=pack.build(source,out/city/"union",city,keys_override=keys,**common)
        for k in keys:
            ident=pack.name(k)
            single=pack.build(source,out/city/ident,city,keys_override=[k],**common)
            a=single["packs"][ident]["blocks"];b=union["packs"][ident]["blocks"]
            labels={x for x in set(a)|set(b) if x=="links" or x=="access" or x.startswith("snap_")}
            changed=sorted(x for x in labels if a.get(x,{}).get("sha256")!=b.get(x,{}).get("sha256"))
            row={"city":city,"owner":ident,"blocks":len(labels),"changed":changed,"linksEqual":a["links"]["sha256"]==b["links"]["sha256"],"accessEqual":a["access"]["sha256"]==b["access"]["sha256"]}
            reports.append(row);print("CW5_BORDER_PARITY",json.dumps(row),flush=True)
    (out/"border-parity.json").write_text(json.dumps(reports,indent=2))
    assert len(reports)==6 and all(not r["changed"] for r in reports),"Owner payload depends on extraction window"
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for arg in ("source","catalogue","out"):p.add_argument("--"+arg,type=pathlib.Path,required=True)
    p.add_argument("--source-sha",required=True);a=p.parse_args()
    compare(a.source,a.catalogue,a.out,a.source_sha)
