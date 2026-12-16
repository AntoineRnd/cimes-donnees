"""Diagnostic heritage join: enrich saved references from official Merimee CSV.
No new Wikipedia/Wikidata/Commons requests; no catalogue edits or approvals."""
import argparse,collections,csv,hashlib,json,pathlib,re
from photo_v4_heritage_pilot import norm,choose
from photo_v4_join_pilot import load_catalogue
from photo_v4_recover import coords,load_frozen,distance
from rarity_frozen_delivery import EXPECTED
def coordinate(raw):
    # WGS84 fields may be lat,lon or lon,lat. Mainland France ranges disambiguate.
    if not raw:return None
    vals=re.findall(r"-?\d+(?:\.\d+)?",str(raw))
    if len(vals)!=2:return None
    a,b=map(float,vals)
    if 40<=a<=52 and -7<=b<=10:return (a,b)
    if 40<=b<=52 and -7<=a<=10:return (b,a)
    return None
def read_merimee(f,refs):
    csv.field_size_limit(16_000_000)
    found=collections.defaultdict(list)
    with f.open(encoding="utf-8-sig",newline="") as stream:
        header=stream.readline();stream.seek(0)
        dialect=csv.Sniffer().sniff(header,delimiters=";,\t|")
        reader=csv.DictReader(stream,dialect=dialect)
        fields={norm(k):k for k in reader.fieldnames}
        ref=fields["reference"];geo=fields["coordonnees au format wgs84"]
        names=[fields[k] for k in ("denomination de l edifice","autre appellation de l edifice","titre editorial de la notice") if k in fields]
        for row in reader:
            r=str(row.get(ref,"")).strip().upper()
            if r in refs:
                c=coordinate(row.get(geo))
                if c:found[r].append({"coords":c,"names":[row[k] for k in names if row.get(k)]})
    return found
def main():
    p=argparse.ArgumentParser()
    for arg in ("catalogue","registry","departments","table","merimee","output"):
        p.add_argument("--"+arg,type=pathlib.Path,required=True)
    a=p.parse_args()
    rows=json.loads(a.table.read_text());assert len(rows)==973
    official=read_merimee(a.merimee,{r["ref"] for r in rows})
    enriched=[]
    for r in rows:
        options=official.get(r["ref"],[])
        points={tuple(x["coords"]) for x in options}
        if len(points)==1:
            enriched.append({**r,"coords":next(iter(points)),"official_names":sorted({n for x in options for n in x["names"]})})
    rarity=load_frozen(a.registry,EXPECTED);places=load_catalogue(a.catalogue)
    deps=json.loads(a.departments.read_text());assert deps["registry_sha256"]==EXPECTED
    matches=[];nearby=[];stats=collections.Counter()
    for dep,ids in deps["departments"].items():
        relevant=[r for r in enriched if r["department"]==dep]
        for k in ids:
            if k not in rarity:continue
            place=places[k];pt=coords(place)
            if not pt:stats["catalogue_missing_coords"]+=1;continue
            stats["catalogue_with_coords"]+=1
            if r:=choose(place,relevant):
                matches.append({"id":k,"catalogue_name":place.get("n"),"existing":place.get("img"),"rarity":rarity[k],**r})
            else:
                # Close matches are retained for diagnosis only, not approvals.
                best=sorted(((distance(pt,r["coords"]),r) for r in relevant),key=lambda x:x[0])[:1]
                if best and best[0][0]<=150:
                    d,r=best[0]
                    if not place.get("img"):nearby.append({"id":k,"catalogue_name":place.get("n"),"category":place.get("c"),"rarity":rarity[k],"metres":round(d),"monument":r})
    summary={"input_rows":len(rows),"geocoded_rows":len(enriched),"official_refs_with_coords":len(official),"catalogue_coordinate_counts":dict(stats),"exact_matches":len(matches),"positive_controls_already_with_photo":sum(bool(r["existing"]) for r in matches),"new_photo_candidates":sum(not r["existing"] for r in matches),"nearby_unmatched_missing_photo":len(nearby),"published":0,"visual_validated":0,"wikidata_calls":0,"merimee_sha256":hashlib.sha256(a.merimee.read_bytes()).hexdigest()}
    a.output.mkdir(parents=True,exist_ok=True)
    for n,v in (("summary.json",summary),("geocoded-table.json",enriched),("exact-matches.json",matches),("nearby-unmatched.json",nearby)):
        (a.output/n).write_text(json.dumps(v,ensure_ascii=False,indent=2))
    print(json.dumps(summary,ensure_ascii=False),flush=True)
    print("New candidates:",json.dumps([{"name":r["catalogue_name"],"ref":r["ref"],"file":r["file"],"distance_m":r["subject_distance_m"]} for r in matches if not r["existing"]][:30],ensure_ascii=False),flush=True)
    assert len(enriched)>0,"No official coordinates joined"
    assert summary["positive_controls_already_with_photo"]>0,"No positive controls; geographic or name join still broken"
if __name__=="__main__":main()
