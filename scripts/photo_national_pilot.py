"""National read-only inventory and bounded regional photo discovery.

One runner, sequential requests, individual regional reports, no production writes.
Inventory uses the catalogue snapshot checked out by this workflow.
"""
import argparse
import collections
import json
import pathlib
import subprocess
import sys
import time

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--per-region",type=int,default=30)
    parser.add_argument("--output",default="photo-national")
    a=parser.parse_args()
    if not 1<=a.per_region<=200:
        parser.error("per-region must be between 1 and 200")
    out=pathlib.Path(a.output)
    out.mkdir(parents=True,exist_ok=True)
    inventory=[]
    for region in sorted(pathlib.Path("data").iterdir()):
        if not region.is_dir() or not (region/"lieux").is_dir():
            continue
        places={}
        for path in sorted((region/"lieux").glob("*.json")):
            if path.name=="index.json": continue
            for p in json.loads(path.read_text(encoding="utf-8")).get("elements",[]):
                places.setdefault(str(p["id"]),bool(p.get("img")))
        if places:
            inventory.append({"region":region.name,"places":len(places),"existing_refs":sum(places.values()),"missing":len(places)-sum(places.values())})
    if not inventory:
        raise RuntimeError("no catalog regions found")
    manifest={"inventory":inventory,"national_region_total":len(inventory),
        "region_place_sum":sum(r["places"] for r in inventory),
        "region_reference_sum":sum(r["existing_refs"] for r in inventory),
        "note":"Regional sums may include cross-region duplicates. Candidate samples are not national coverage estimates. No publication approvals.",
        "sample_limit_per_region":a.per_region,"results":[]}
    def save():
        (out/"summary.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    save()
    for r in inventory:
        region=r["region"]
        target=out/region
        target.mkdir(exist_ok=True)
        report=target/"audit.json"
        if not r["missing"]:
            manifest["results"].append({"region":region,"status":"no_missing_references"})
            save()
            continue
        limit=min(a.per_region,r["missing"])
        success=False
        for attempt in range(1,3):
            report.unlink(missing_ok=True)
            args=[sys.executable,"scripts/photo_audit.py","--region",region,"--limit",str(limit),"--output",str(report)]
            try:
                subprocess.run(args,check=True,timeout=1200)
                data=json.loads(report.read_text(encoding="utf-8"))
                if data["searched"]!=limit or sum(data.get("errors",{}).values())>=30:
                    raise RuntimeError("incomplete regional sample")
                review=pathlib.Path("photo-review.html")
                if review.exists(): review.replace(target/"review.html")
                summary={k:v for k,v in data.items() if k!="results"}
                manifest["results"].append({"region":region,"status":"success","attempt":attempt,**summary})
                success=True
                break
            except (subprocess.SubprocessError,OSError,ValueError,RuntimeError,KeyError) as e:
                print(region,"attempt",attempt,type(e).__name__,str(e)[:200],flush=True)
                if attempt==1: time.sleep(30)
        if not success:
            manifest["results"].append({"region":region,"status":"failed_or_partial","attempt":2})
        save()
    failures=[r["region"] for r in manifest["results"] if r["status"]=="failed_or_partial"]
    print("National inventory:",manifest["national_region_total"],"regions",manifest["region_place_sum"],"regional place entries",flush=True)
    print("Failed regions:",failures,flush=True)
    if failures: raise SystemExit(2)

if __name__=="__main__":
    main()
