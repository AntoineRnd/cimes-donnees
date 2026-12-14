"""Read-only pilot for the historical POP photo index, not image licensing.
No photographs are downloaded and no catalogue entries are changed.
"""
import csv
import io
import json
import pathlib
import re
from photo_external_pilot import get, norm, name_evidence, GENERIC

DATASET="https://www.data.gouv.fr/api/1/datasets/photographies-serie-monuments-historiques-de-1851-a-1914-3/"

def fields(row):
    return {norm(k).replace(" ","_"):str(v or "") for k,v in row.items() if k}

def candidate(place,row,communes):
    r=fields(row)
    dept=r.get("code_dpt") or r.get("departement") or r.get("dpt") or ""
    region=norm(r.get("region") or r.get("ancienne_regions") or "")
    if not (re.search(r"\b(?:38|73|26|74|isere|savoie|drome)\b",norm(dept)) or "rhone alpes" in region): return None
    title=r.get("edif") or r.get("edifice") or r.get("denomination") or ""
    caption=r.get("leg") or r.get("legende") or ""
    evidence=name_evidence(place["name"],title) or name_evidence(place["name"],caption)
    distinctive=set(norm(place["name"]).split())-GENERIC
    if not evidence and len(distinctive)>=2 and distinctive<=set(norm(title+" "+caption).split()):
        evidence="combined_tokens"
    if not evidence: return None
    commune=r.get("commune","")
    expected=communes.get(place["id"])
    if expected and norm(commune)!=norm(expected): return None
    return {"place_id":place["id"],"title":title,"caption":caption,"commune":commune,"department":dept,
            "author":r.get("autp") or r.get("auteur") or r.get("autoeu"),"reference":r.get("ref") or r.get("reference") or r.get("num") or r.get("numero"),
            "identity_evidence":evidence,"known_commune_matches":bool(expected),
            "status":"candidate_identity_and_photo_rights_to_verify"}

def main():
    panel=json.loads(pathlib.Path("scripts/photo_external_panel.json").read_text())
    out=pathlib.Path("photo-pop-pilot.json")
    report={"panel_size":len(panel["places"]),"source":DATASET,"status":"partial","photos_verified":0,"publication_approved":0}
    try:
        dataset=json.loads(get(DATASET,5_000_000))
        resources=[r for r in dataset["resources"] if str(r.get("format","")).lower()=="csv"]
        if not resources: raise RuntimeError("no CSV resource")
        resource=resources[0]
        report["resource"]={"id":resource.get("id"),"url":resource["url"],"dataset_license":dataset.get("license")}
        raw=get(resource["url"],40_000_000)
        try: txt=raw.decode("utf-8-sig")
        except UnicodeDecodeError: txt=raw.decode("cp1252")
        dialect=csv.Sniffer().sniff(txt[:65536],delimiters=";,\t")
        csv.field_size_limit(2_000_000)
        reader=csv.DictReader(io.StringIO(txt),dialect=dialect)
        report["csv_fields"]=reader.fieldnames
        schema=fields(dict.fromkeys(reader.fieldnames or [],""))
        if not any(k in schema for k in ("edif","edifice","denomination","leg","legende")): raise RuntimeError("unrecognized subject fields")
        communes={n["id"]:n["commune"] for n in panel["pop_identity_notices"]}
        matches={}
        rows=0
        for row in reader:
            rows+=1
            for place in panel["places"]:
                c=candidate(place,row,communes)
                if c:
                    v=matches.setdefault(place["id"],[])
                    if len(v)<10: v.append(c)
        report.update({"rows_scanned":rows,"places_with_candidates":len(matches),"candidates":matches,"status":"candidate_scan_complete"})
    except (OSError,ValueError,RuntimeError,KeyError,csv.Error) as e:
        report["error"]=type(e).__name__+": "+str(e)[:200]
    finally:
        out.write_text(json.dumps(report,ensure_ascii=False,indent=2))
        print({k:v for k,v in report.items() if k!="candidates"},flush=True)
    if report["status"]!="candidate_scan_complete": raise SystemExit(2)
if __name__=="__main__": main()
