"""Read-only external-source overlap pilot. No images or catalogue writes.

Uses the official regional CSV (public, no account needed). The simplified CSV
does not generally expose media rights: a POI match is not a photo match.
POP notices are curated identity evidence, never assumed to license images.
"""
import argparse
import collections
import csv
import io
import json
import math
import pathlib
import re
import unicodedata
import urllib.parse
import urllib.request

DATASET="https://www.data.gouv.fr/api/1/datasets/datatourisme-la-plateforme-nationale-des-donnees-touristiques/"
UA="CimesPhotoAudit/1.3 (contact@novsite.fr)"
MAX_BYTES=120_000_000
GENERIC=set("le la les de du des d l un une au aux parc jardin tour eglise chapelle fontaine lac pont mairie chateau belvedere monument musee site source grotte cascade mine mines fort porte fresque calvaire ville saint sainte st sur sous dans sans nom col sommet roche bois bassin lavoir arbre reserve espace naturel sensible moulin grande petit".split())

def norm(s):
    return " ".join(re.sub(r"[^a-z0-9 ]"," ",unicodedata.normalize("NFKD",str(s or "").lower()).encode("ascii","ignore").decode()).split())

def distance_m(a,b,c,d):
    return math.hypot((a-c)*111195,(b-d)*111195*math.cos(math.radians((a+c)/2)))

def coordinate(v):
    x=float(str(v).replace(",","."))
    if not math.isfinite(x): raise ValueError("invalid coordinate")
    return x

def name_evidence(name, other):
    a,b=norm(name),norm(other)
    if "sans nom" in a: return None
    distinctive=set(a.split())-GENERIC
    if not distinctive or not b: return None
    if a==b: return "exact"
    if len(distinctive)>=2 and distinctive<=set(b.split()): return "distinctive_tokens"
    if len(distinctive)==1 and len(next(iter(distinctive)))>=6 and (" "+a+" ") in (" "+b+" "): return "specific_phrase"
    return None

def diagnostic(place,row):
    """Expose name/coordinate mismatches without accepting them."""
    name=row.get("Nom_du_POI") or ""
    if not name: return None
    try:
        lat,lon=coordinate(row["Latitude"]),coordinate(row["Longitude"])
        if not -90<=lat<=90 or not -180<=lon<=180: return None
        dist=distance_m(place["lat"],place["lon"],lat,lon)
    except (ValueError,TypeError,KeyError): return None
    a,b=norm(place["name"]),norm(name)
    distinct=set(a.split())-GENERIC
    overlap=distinct & set(b.split())
    if not overlap or dist>10000: return None
    if not (dist<=2000 or (distinct<=set(b.split()) and len(distinct)>=2)): return None
    return {"name":name,"distance_m":round(dist),"name_evidence":name_evidence(place["name"],name),
            "shared_distinctive_tokens":sorted(overlap),"categories":row.get("Categories_de_POI"),
            "uri":row.get("URI_ID_du_POI"),"description_present":bool(str(row.get("Description") or "").strip().lower() not in ("","null","none")),
            "producer":row.get("Createur_de_la_donnee"),"last_update":row.get("Date_de_mise_a_jour")}

def assess(place,row):
    kind=name_evidence(place["name"],row.get("Nom_du_POI"))
    if not kind: return None
    try:
        lat,lon=coordinate(row["Latitude"]),coordinate(row["Longitude"])
        if not -90<=lat<=90 or not -180<=lon<=180: return None
        dist=distance_m(place["lat"],place["lon"],lat,lon)
    except (ValueError,TypeError,KeyError): return None
    if dist>500: return None
    uri=row.get("URI_ID_du_POI","")
    u=urllib.parse.urlsplit(uri)
    if u.scheme not in ("http","https") or u.hostname not in ("data.datatourisme.fr","data.datatourisme.gouv.fr"): return None
    categories=row.get("Categories_de_POI","")
    if not any(t in categories for t in ("CulturalSite","NaturalHeritage","NaturalSite","PlaceOfInterest")): return None
    # Tours/events/accommodation can share a name but are not the physical site.
    if any(t in categories for t in ("#Tour|","#WalkingTour","#CyclingTour","#EntertainmentAndEvent","#Accommodation","#FoodEstablishment")): return None
    return {"place_id":place["id"],"source":"datatourisme","name":row["Nom_du_POI"],"uri":uri,
            "distance_m":round(dist),"name_evidence":kind,"categories":categories,
            "commune":row.get("Code_postal_et_commune"),"producer":row.get("Createur_de_la_donnee"),
            "last_update":row.get("Date_de_mise_a_jour"),"status":"identity_candidate_media_unverified"}

def get(url,limit):
    if urllib.parse.urlsplit(url).scheme!="https": raise ValueError("HTTPS required")
    req=urllib.request.Request(url,headers={"User-Agent":UA})
    with urllib.request.urlopen(req,timeout=90) as r:
        if int(r.headers.get("Content-Length","0") or 0)>limit: raise ValueError("resource over size budget")
        data=r.read(limit+1)
        if len(data)>limit: raise ValueError("resource over size budget")
        return data

def choose_resource(dataset):
    resources=[r for r in dataset.get("resources",[]) if re.search(r"datatourisme[._-]reg[._-]ara(?:[._-]|$)",str(r.get("title",""))+" "+str(r.get("url","")),re.I) and str(r.get("format","")).lower().startswith("csv")]
    if not resources: raise RuntimeError("regional CSV resource not found")
    return sorted(resources,key=lambda r:str(r.get("last_modified") or ""),reverse=True)[0]

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",default="photo-external-pilot.json")
    a=p.parse_args()
    panel=json.loads(pathlib.Path("scripts/photo_external_panel.json").read_text(encoding="utf-8"))
    report={"panel_size":len(panel["places"]),"source_run":panel["source_run"],
            "pop_identity_notices":panel["pop_identity_notices"],"datatourisme_matches":[],
            "photos_verified":0,"publication_approved":0,"status":"partial"}
    out=pathlib.Path(a.output)
    try:
        metadata=json.loads(get(DATASET,5_000_000))
        resource=choose_resource(metadata)
        report["regional_resource"]={"id":resource.get("id"),"title":resource.get("title"),"url":resource.get("url")}
        raw=get(resource["url"],MAX_BYTES)
        csv.field_size_limit(2_000_000)
        reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig"),newline=""))
        report["csv_fields"]=reader.fieldnames
        required={"Nom_du_POI","Latitude","Longitude","URI_ID_du_POI","Categories_de_POI"}
        if not required<=set(reader.fieldnames or []): raise RuntimeError("CSV schema differs")
        matches=collections.defaultdict(list)
        diagnostics=collections.defaultdict(list)
        count=0
        for row in reader:
            count+=1
            for place in panel["places"]:
                match=assess(place,row)
                if match: matches[place["id"]].append(match)
                candidate=diagnostic(place,row)
                if candidate: diagnostics[place["id"]].append(candidate)
        report["csv_rows_scanned"]=count
        report["datatourisme_matches"]=[m for v in matches.values() for m in sorted(v,key=lambda x:(x["distance_m"],x["uri"]))[:3]]
        report["places_with_datatourisme_identity_candidates"]=len(matches)
        report["diagnostic_candidates"]=[{"place_id":i,"candidates":sorted(v,key=lambda x:(not bool(x["name_evidence"]),-len(x["shared_distinctive_tokens"]),x["distance_m"]))[:5]} for i,v in diagnostics.items()]
        report["places_with_diagnostic_candidates"]=len(diagnostics)
        report["places_with_description_candidates"]=sum(any(c["description_present"] for c in v) for v in diagnostics.values())
        report["status"]="identity_pilot_complete"
    except (OSError,ValueError,RuntimeError,KeyError,csv.Error) as e:
        report["error"]=type(e).__name__+": "+str(e)[:200]
    finally:
        out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print({k:v for k,v in report.items() if k not in ("datatourisme_matches","pop_identity_notices","csv_fields","diagnostic_candidates")},flush=True)
    if report["status"]!="identity_pilot_complete": raise SystemExit(2)

if __name__=="__main__":
    main()
