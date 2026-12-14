"""Reference-only review of the exact 42-place discovery artifact.
No claim of visual inspection; preserve sources and rights metadata.
"""
import argparse,json,pathlib
PICKS={
"a247184648":("Hoedic_Port_Croix_Ancien_Fort_22072015_-_panoramio.jpg","Named ancient fort on Hoedic; check framing."),
"n1383054804":("Sommet_du_grand_Pinier_ou_pic_Brun_(3117_m)_Parc_National_des_Ecrin,_Hautes-Alpes,_France_DSC_0924.jpg","Article and file identify summit; check summit versus view from summit."),
"n3050323163":("Dent_de_Barme_seen_from_the_Col_de_Susanfe_-_panoramio.jpg","Explicit summit name and viewpoint."),
"w38327851":("Villa_Savoye_en_2014.jpg","Article primary; nonfree discovery lead only."),
"w48733778":("Aerial_view_of_the_Lequin_Fort_and_Beach_on_Porquerolles_Island,_France_(53697927843).jpg","Exact named fort; aerial overview."),
"w85224477":("Paris_16_-_Villa_Jeanneret-Raaf_-2.JPG","Article primary; nonfree discovery lead only."),
"w85224488":("La_maison_La_Roche_de_Le_Corbusier_(Paris)_(30415362708).jpg","Exact named house and geotag; architecture rights pending."),
"n35308286":("Canigou_face_Est.jpg","Named east face and local geotag."),
"n7787911502":("Mont_Rouch_de_France_05.07.2026.jpg","Exact named mountain; location and composition pending."),
"n4354560524":("Belle-Ile_Taillefer_blaukauss_(1).jpg","Taillefer article secondary; check fort visible, not just headland."),
"n4357285689":("Petite_aiguille_Verte.png","Article primary; check actual photograph and depicted summit."),
"n2477013497":("Parpaillon_indication_27-26mod.jpg","Article primary; annotated image may be unsuitable; reserve lead.")
}
REJECT={
"a357186618":"Article images of another fort or aircraft.",
"a5628805":"Fort Napoléon des Saintes homonym thousands of km away.",
"n11075338758":"Le Cellier homonym hundreds of km away.",
"n11281771895":"Ardèche homonym; target near Morgiou.",
"n1929497387":"Unverified cave homonyms and neighboring landscapes.",
"n11646994233":"Finsteraarhorn is another summit.",
"n2037238366":"Finsteraarhorn is another summit.",
"n389047619":"Finsteraarhorn is another summit.",
"n2941239789":"Chenonceau is another château.",
"w293127733":"Chenonceau is another château.",
"w65654251":"Beaumont in Belgium and unrelated images.",
"w331649100":"Wikidata location conflict and potential homonym.",
"n2990809754":"Generic archaeology and surrounding coastline, not verified cave.",
"n4878029814":"Generic illustration and nearby unrelated bus stop.",
"w87189057":"Generic Arc de Triomphe illustration."
}
def main():
    a=argparse.ArgumentParser()
    a.add_argument("--source",type=pathlib.Path,required=True)
    a.add_argument("--output",type=pathlib.Path,required=True)
    args=a.parse_args();rows=json.loads(args.source.read_text())
    assert len(rows)==42 and sum(len(r["candidates"]) for r in rows)==511
    result=[]
    for r in rows:
        i=r["id"];sel=None;reason=REJECT.get(i,"Insufficient subject-specific evidence; targeted search or community contribution.")
        if i in PICKS:
            file,reason=PICKS[i]
            hits=[c for c in r["candidates"] if c["source_page"].endswith(":"+file)]
            assert len(hits)==1,(i,file)
            sel=hits[0]
        result.append({"id":i,"name":r["name"],"qid":r["qid"],"category":r["category"],"candidate_count":len(r["candidates"]),"selection":sel,"reason":reason,"status":"reference_shortlist" if sel else "unresolved","visual_verified":False,"publication_approved":False})
    report={"reviewed_places":len(result),"shortlisted":sum(bool(r["selection"]) for r in result),"unresolved":sum(not r["selection"] for r in result),"publication_approved":0,"rows":result}
    args.output.parent.mkdir(exist_ok=True,parents=True);args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print("EXCEPTIONAL_REFERENCE_REVIEW",json.dumps({k:v for k,v in report.items() if k!="rows"}),flush=True)
if __name__=="__main__":main()
