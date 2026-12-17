"""Finalize human-audited V6 families without publication, and freeze one rescue pass."""
import argparse,collections,csv,html,json,pathlib,re,math
from photo_families_v6 import fixtures,extra_title_exclusion,HOLD_IDS,review
from photo_v5_castle_full_audit import write_json,csv_rows

FAMILIES=("chapelle","lac","cascade")
EXPECTED={"chapelle":(70,51,10,9,40,17089546716),"lac":(100,77,10,13,45,17090051624),"cascade":(102,85,2,15,41,17090541518)}
def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def load_grid(p):
    with p.open(encoding="utf-8-sig") as f:return list(csv.DictReader(f,delimiter=";"))
def make_photo(r,c,grid,validation,audit):
    return {"id":r["id"],"nom":r["name"],"commune":(grid or {}).get("commune") or None,"rarete":r["rarity"],"categorie":r["type"],"pageid":str(c["pageid"]),"fichier":c["file"],"photo_url":c["url"],"source_commons":c["page"],"licence":c["licence"],"license_url":c["license_url"],"auteur":html.unescape(re.sub("<[^>]+>","",c["artist"])),"auteur_original":c["artist"],"largeur_px":c["width"],"hauteur_px":c["height"],"validation":validation,"audit":audit,"numero_audit":int(grid["numero"]) if grid else None,"lat":r["lat"],"lon":r["lon"]}
def manifest(photos,source,count,status):
    return {"schema_version":1,"status":status,"source":source,"audit_count":count,"approved_count":len(photos),"photos":sorted(photos,key=lambda r:r["id"])}
def stage(a):
    labels=read(a.labels);validations={};rescue=[];newchap=[];panoramas=[];diag=[];sampled=[];reports={}
    for family in FAMILIES:
        folder=a.saved/family
        pool=read(folder/"candidats-v6.json");pool_by={r["id"]:r for r in pool}
        selection=read(folder/"audit-selection.json");sel_by={r["id"]:r for r in selection}
        original=load_grid(folder/"grille-controle.csv");original_by={r["id"]:r for r in original}
        count,correct,incorrect,uncertain,survey_good,artifact=EXPECTED[family]
        verdicts=labels[family];by_id={l["id"]:l for l in verdicts}
        assert len(verdicts)==len(by_id)==len(original)==len(original_by)==len(selection)==len(sel_by)==count
        assert set(by_id)==set(original_by)==set(sel_by)<=set(pool_by)
        assert collections.Counter(l["verdict"] for l in verdicts)=={"correct":correct,"incorrect":incorrect,"incertain":uncertain}
        assert sum(o["sondage"]=="True" for o in original)==50
        assert sum(by_id[o["id"]]["verdict"]=="correct" for o in original if o["sondage"]=="True")==survey_good
        kept=[]
        for o in original:
            r=pool_by[o["id"]];c=r["candidates"][0];l=by_id[r["id"]]
            assert l["numero"]==o["numero"] and l["pageid"]==o["pageid"]==str(c["pageid"])==str(sel_by[r["id"]]["candidates"][0]["pageid"])
            assert c["file"]==o["fichier"] and c["page"]==o["commons"] and c["licence"]==o["licence"] and c["license_url"]==o["license_url"]
            assert str(c["width"])==o["largeur_px"] and str(c["height"])==o["hauteur_px"]
            if l["verdict"]=="correct":
                assert r["id"] not in HOLD_IDS
                kept.append(make_photo(r,c,o,"correct",f"Claude-V6-{family}-2026-12-17"))
                continue
            alt=r["candidates"][1] if len(r["candidates"])>=2 else None
            reason=HOLD_IDS.get(r["id"]) or ("sans_deuxieme_candidat" if not alt else "exclusion_nouveau_titre" if extra_title_exclusion(family,alt["file"]) else "a_controler")
            diag.append({"categorie":family,"id":r["id"],"lieu":r["name"],"premier_verdict":l["verdict"],"ancienne_photo":c["file"],"deuxieme_pageid":str(alt["pageid"]) if alt else "","deuxieme_photo":alt["file"] if alt else "","etat":reason})
            if reason=="a_controler":
                rescue.append({**r,"candidates":[alt],"passage":"rattrapage_unique","ancienne_photo":c["file"],"sondage":False,"commune_known":o["commune"],"code_insee_known":o["code_insee"]})
        validations[family]=manifest(kept,f"Audit V6 {family} / artefact {artifact}",count,"validated_for_integration_not_published")
        unseen=[r for r in pool if r["id"] not in by_id]
        assert all(r["rarity"]=="classique" for r in unseen)
        for r in unseen:
            c=r["candidates"][0]
            if r["id"] in HOLD_IDS or extra_title_exclusion(family,c["file"]):
                diag.append({"categorie":family,"id":r["id"],"lieu":r["name"],"premier_verdict":"non_audite","ancienne_photo":c["file"],"deuxieme_pageid":"","deuxieme_photo":"","etat":"nouveau_titre_exclu_avant_audit"})
                continue
            if family=="chapelle":
                newchap.append({**r,"passage":"premier_classiques_restantes","sondage":False})
            elif family=="lac":
                ratio=max(c["width"],c["height"])/min(c["width"],c["height"])
                if ratio>=3.5:
                    panoramas.append({**r,"passage":"premier_panorama_a_controler","sondage":False})
                else:
                    sampled.append(make_photo(r,c,None,"accepted_by_family_sample_not_individually_reviewed","Claude-V6-lac-sondage-45-sur-50"))
        reports[family]={"audited":count,"human_correct":correct,"survey_correct":survey_good,"survey_size":50,"unseen_classic":len(unseen),"classic_in_survey":sum(o["rarete"]=="classique" and o["sondage"]=="True" for o in original),"classic_survey_correct":sum(o["rarete"]=="classique" and o["sondage"]=="True" and by_id[o["id"]]["verdict"]=="correct" for o in original)}
    assert sum(x["approved_count"] for x in validations.values())==213
    assert len({r["id"] for m in validations.values() for r in m["photos"]})==213
    assert len(sampled)==175 and len(panoramas)==5
    assert len(newchap)==238 and len(rescue)==34
    assert len({r["id"] for r in newchap+rescue+panoramas})==277
    validations["lacs-classiques-sondage"]=manifest(sampled,"Audit V6 lac / artefact 17090051624 / sondage 45 sur 50, 33 sur 37 classiques",50,"sample_accepted_provisional_not_published")
    validations["lacs-classiques-sondage"]["sample_correct"]=45
    validations["lacs-classiques-sondage"]["sample_classic_correct"]=33
    validations["lacs-classiques-sondage"]["sample_classic_size"]=37
    names={"chapelle":"chapelles","lac":"lacs","cascade":"cascades","lacs-classiques-sondage":"lacs-classiques-sondage"}
    a.out.mkdir(parents=True,exist_ok=True)
    for k,obj in validations.items():
        name=names[k]+".json"
        write_json(a.out/name,obj)
        if a.approved:
            assert read(a.approved/name)==obj,f"Committed registry mismatch: {name}"
    csv_rows(a.out/"decisions-rattrapage.csv",diag)
    groups={"chapelles-classiques":newchap,"rattrapage-et-panoramas":rescue+panoramas}
    for group,rows in groups.items():
        write_json(a.out/(group+"-selection.json"),[{"numero":i+1,**r} for i,r in enumerate(rows)])
    summary={"first_human_validated":213,"sample_based_provisional":len(sampled),"chapelles_remaining_to_review":len(newchap),"rescue":len(rescue),"panoramas_pending":len(panoramas),"rescue_decisions":dict(collections.Counter(r["etat"] for r in diag if r["premier_verdict"]!="non_audite")),"excluded_unreviewed_title":sum(r["etat"]=="nouveau_titre_exclu_avant_audit" for r in diag),"families":reports,"published":0}
    write_json(a.out/"final-summary.json",summary)
    print("FAMILIES_FINAL_SUMMARY",json.dumps(summary),flush=True)
    if a.group:
        chosen=read(a.out/(a.group+"-selection.json"))
        dest=a.out/a.group;dest.mkdir(exist_ok=True)
        s={"family":a.group,"total_audit_unique":len(chosen),"survey_size":0,"visual_validated":0,"published":0}
        review(a.group,chosen,s,dest)
def main():
    p=argparse.ArgumentParser()
    for k in ("saved","labels","out"):p.add_argument("--"+k,type=pathlib.Path,required=True)
    p.add_argument("--approved",type=pathlib.Path)
    p.add_argument("--group",choices=("chapelles-classiques","rattrapage-et-panoramas"))
    a=p.parse_args();fixtures();stage(a)
if __name__=="__main__":main()
