"""Re-bucket existing territory IDs from the approved registry without changing geometry."""
import argparse,collections,hashlib,json,pathlib,re
from rarity_frozen_delivery import EXPECTED,LABELS,COUNTS,write
def reclassify(payload,registry):
    assert payload["schema"]==1
    assert payload["catalogue"]=="f286448a96c1d44420cbfac1b6139e38d3b81b06"
    assert payload["geometry"]=="9cf294cf473b7e386016ee58869ef40cc75d5da4"
    rows={};changed=0
    for code,row in payload["rows"].items():
        assert len(row)==4 and isinstance(row[0],str)
        ids=[id for group in row[1:] for id in group]
        assert len(ids)==len(set(ids)),f"Duplicate ID in {code}"
        groups=[[],[],[]]
        for i,group in enumerate(row[1:]):
            for id in group:
                assert id in registry,f"Unknown territory ID {id} ({code})"
                target=LABELS.index(registry[id])
                changed+=target!=i
                groups[target].append(id)
        assert sorted(ids)==sorted(id for group in groups for id in group)
        rows[code]=[row[0],*[sorted(g) for g in groups]]
    return {**payload,"rarity_registry_sha256":EXPECTED,"rows":rows},changed
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--registry",required=True,type=pathlib.Path)
    p.add_argument("--inventory",required=True,type=pathlib.Path)
    p.add_argument("--out",required=True,type=pathlib.Path)
    a=p.parse_args()
    raw=a.registry.read_bytes()
    assert hashlib.sha256(raw).hexdigest()==EXPECTED
    registry=json.loads(raw);assert collections.Counter(registry.values())==COUNTS
    count=changes=0
    all_rows={}
    for f in sorted(a.inventory.glob("*.json")):
        if f.name=="manifest.json":continue
        assert re.fullmatch(r"(?:[0-9]{2}|2[AB])\.json",f.name),f"Unknown inventory file {f.name}"
        data=json.loads(f.read_text())
        result,changed=reclassify(data,registry)
        assert not set(all_rows)&set(result["rows"])
        all_rows.update(result["rows"])
        write(a.out/f.name,result);count+=len(result["rows"]);changes+=changed
    assert count>0
    manifest=json.loads((a.inventory/"manifest.json").read_text())
    assert manifest["qualified"]==count
    manifest["witnesses"]={code:[len(g) for g in all_rows[code][1:]] for code in manifest["witnesses"]}
    manifest["rarity_registry_sha256"]=EXPECTED
    write(a.out/"manifest.json",manifest)
    print(json.dumps({"territory_rows":count,"reclassified_memberships":changes,"registry_sha256":EXPECTED,"geometry_unchanged":True}))
if __name__=="__main__":main()
