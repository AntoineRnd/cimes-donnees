"""V6 family-specific metadata screening + one frozen sample and full notable audit.
Uses existing national evidence. No new searches; no auto validation/publication."""
import argparse,collections,csv,html,json,math,pathlib,random,re,time,urllib.error
from PIL import Image,ImageOps,ImageDraw,ImageFont
from photo_v6_castle_selection import norm,STOP
from photo_v4_join_pilot import licence,photo_name
from photo_v4_castle_review import commune,wrap,FONT,BOLD
from photo_v5_castle_full_audit import write_json,csv_rows
from photo_v6_castle_work import fetch,ellipsize

TYPES={
"chapelle":r"chapelles?|chapels?|kapelle|couvents?|convents?|abbayes?|abbeys?|oratoires?|ermitage",
"lac":r"lacs?|etangs?|lakes?|ponds?|plans? d eau|retenues?|reservoirs?|mares?|bassins?|lagunes?",
"cascade":r"cascades?|waterfalls?|chutes?|sauts?|cascat[ae]",
}
COMMON_BAD=r"information boards?|cartes? postales?|postcards?|plans? cadastraux|plan de situation|maps?|blasons?|gravures?|plaques?|panneaux?|logos?|portraits?|archives?|ad|expositions?|festivals?|boites? (?:a|aux) livres?|playgrounds?|aires? de jeux|barriques?|pigeonniers?|centres? commerciaux|shopping cent(?:er|re)s?"
RELIGIOUS_INTERIOR_BAD=r"nefs?|voutes?|ceilings?|interieurs?|interiors?|choeurs?|churs?|plafonds?|autels?|fresques?|"
CHAPEL_BAD=RELIGIOUS_INTERIOR_BAD+r"ex votos?|exvotos?|coupoles?|sculptures?|interieurs?|interiors?|details?|vitrau[x]|vitrail|stained glass|autels?|altars?|statues?|colonnes?|fenetres?|windows?|niches?|portes?|doors?|portails?|grilles?|escaliers?|salles?|salons?|halls?|lobb(?:y|ies)|corniches?|balcons?|bibliotheques?|librar(?:y|ies)|dependances?|communs?|piscines?|chais?|belvederes?|chemins?|routes?|rues?|roads?|streets?|depuis|view from|vue vers|cimetieres?|cemeteries?"
LAKE_EXTRA=r"cygnes?|swans?|observatoires?|pavillons?|stations? d epuration"
CASCADE_EXTRA=r"asseche(?:e|s|es)?|en aval|dry waterfall"
HOLD_IDS={"w139253125":"droits_architecte","w183918684":"droits_architecte_a_verifier","w309114310":"hors_perimetre_france","n6297827839":"doublon_catalogue_a_verifier","w533807080":"hors_perimetre_france","w95197572":"hors_perimetre_france","w53152339":"droits_architecte","w88917953":"droits_architecte_a_verifier"}
NATURE_BAD=r"interieurs?|interiors?|details?|poissons?|fishes|insectes?|animaux?|piscines?|barrages? en construction|maquettes?"
RADIUS={"chapelle":150,"lac":400,"cascade":250}
def rx(pattern):return re.compile(r"\b(?:"+pattern+r")\b")
def terms(s):return set(norm(s).split())-STOP-{"file","jpg","jpeg","png","webp"}
def extra_title_exclusion(family,title):
    extra={"chapelle":RELIGIOUS_INTERIOR_BAD+r"ex votos?|exvotos?|coupoles?|sculptures?|information boards?","lac":LAKE_EXTRA+"|information boards?","cascade":CASCADE_EXTRA+"|information boards?"}
    return bool(rx(extra[family]).search(norm(title)))
def rank(family,name,title,cats,exact,edge):
    typ=rx(TYPES[family]);bad=rx(COMMON_BAD+"|"+(CHAPEL_BAD if family=="chapelle" else NATURE_BAD+"|"+(LAKE_EXTRA if family=="lac" else CASCADE_EXTRA)))
    title=norm(title);cats=[norm(c) for c in cats];exact=norm(exact)
    if bad.search(title) or (exact and bad.search(exact)):return None,"title_or_exact_category_excluded"
    t=bool(typ.search(title));linked=bool(exact and typ.search(exact))
    if not (t or linked):return None,"type_missing"
    target=terms(typ.sub(" ",norm(name)))
    # Exact linked category is subject evidence. Otherwise require both type and all distinctive
    # name terms in title or a typed category, never geolocation alone or only the commune.
    ti=bool(target and target<=terms(title))
    ci=any(target and target<=terms(c) and typ.search(c) for c in cats)
    if not (linked or (t and (ti or ci))):return None,"identity_unconfirmed"
    score=70*linked+40*(t and ti)+18*bool(ci)+15*bool(target and ti)
    if edge:
        d=float(edge["distance_m"])
        if d>2000:return None,"distance_veto"
        score+=20*max(0,1-d/RADIUS[family])
        if edge.get("coordinate_type")=="object":score+=5
        if d>RADIUS[family]:score-=30+min(20,(d-RADIUS[family])/5)
    return (round(score,3),ti,bool(ci),sorted(target)),None

def fixtures():
    assert rank("chapelle","Chapelle Saint-Roch","Saint-Roch chapelle.jpg",[],None,{"distance_m":25})[0]
    assert rank("chapelle","Chapelle Saint-Roch","Chapelle Saint-Roch portail.jpg",[],None,{"distance_m":25})[0] is None
    assert rank("chapelle","Chapelle Saint-Roch","Église Saint-Roch.jpg",[],None,{"distance_m":8})[0] is None
    assert rank("lac","Plan d'Eau de Villiers","PlanDEau de Villiers depuis le belvédère.jpg",[],None,{"distance_m":110})[0]
    assert rank("lac","Lac des Dames","Lac des Dames carte postale.jpg",[],None,None)[0] is None
    assert rank("cascade","Cascade de l'Aille","CascadeAille.jpg",[],None,{"distance_m":40})[0]
    assert rank("cascade","Cascade du Saut","Cascade de la Roche.jpg",[],None,{"distance_m":20})[0] is None
    assert rank("lac","Lac Vert","Lac Vert.jpg",[],None,{"distance_m":2100})[0] is None
    for term in ("intérieur","nef","chœur","choeur","voûte","plafond","autel","fresque","ceiling","interior"):
        assert extra_title_exclusion("chapelle",f"Chapelle Saint-Roch {term}.jpg"),term
        assert rank("chapelle","Chapelle Saint-Roch",f"Chapelle Saint-Roch {term}.jpg",[],None,{"distance_m":25})[0] is None,term
    assert not extra_title_exclusion("chapelle","Chapelle du Sacré-Cœur.jpg")
    assert extra_title_exclusion("lac","Lac des Dames - cygne.jpg")
    assert extra_title_exclusion("cascade","Cascade asséchée.jpg")
    assert extra_title_exclusion("cascade","Cascade - en aval.jpg")
    assert not extra_title_exclusion("lac","vue du lac depuis le belvédère.jpg")
    print("FAMILIES_V6_FIXTURES_OK",flush=True)

def candidates(family,p,r,meta,members):
    if r["id"] in HOLD_IDS:return [],{HOLD_IDS[r["id"]]:1}
    edges={str(e["pageid"]):e for e in p["nearby"]}
    links=collections.defaultdict(list)
    for cat in r.get("categories",[]):
        for k in members.get(cat,{}).get("files",{}):links[str(k)].append(cat)
    rejected=collections.Counter();valid=[]
    for k in sorted(set(edges)|set(links),key=int):
        m=meta.get(k,{})
        if not m.get("complete"):rejected["metadata_unavailable"]+=1;continue
        pg=m.get("page") or {}
        if pg.get("ns")!=6 or not pg.get("imageinfo") or not photo_name(pg.get("title","")):rejected["not_photo"]+=1;continue
        ii=pg["imageinfo"][0];rights=licence(ii.get("extmetadata",{}))
        if not rights:rejected["licence_unconfirmed"]+=1;continue
        if min(ii.get("width",0),ii.get("height",0))<400 or ii.get("mime") not in ("image/jpeg","image/png","image/webp") or not ii.get("url") or not ii.get("descriptionurl"):
            rejected["technical_quality_hold"]+=1;continue
        cc=[c["title"].removeprefix("Category:") for c in pg.get("categories",[])]
        exact=next((c for c in sorted(links[k]) if rx(TYPES[family]).search(norm(c))),None)
        ev,reason=rank(family,r["name"],pg["title"],cc,exact,edges.get(k))
        if reason:rejected[reason]+=1;continue
        score,tm,cm,distinct=ev
        valid.append({"pageid":k,"file":pg["title"].removeprefix("File:"),"score":score,"title_match":tm,"category_match":cm,"exact_category":exact,"spatial":edges.get(k),"page":ii["descriptionurl"],"url":ii["url"],"width":ii["width"],"height":ii["height"],"size":ii.get("size"),"mime":ii["mime"],"distinct_name":distinct,"commons_categories":cc,**rights,"status":"candidate_pending_visual_review"})
    return sorted(valid,key=lambda c:(-c["score"],-min(c["width"],c["height"]),int(c["pageid"]))),dict(rejected)

def prepare(family,results,plan,out):
    allrows=json.loads((results/"results.json").read_text())
    meta=json.loads((results/"metadata.json").read_text())
    members=json.loads((results/"category-members.json").read_text())
    by_id={r["id"]:r for r in json.loads(plan.read_text())}
    assert set(by_id)=={r["id"] for r in allrows}
    original=[r for r in allrows if r["candidates"]]
    report=[];allkept=[]
    for r in original:
        p=by_id[r["id"]]; best,why=candidates(family,p,r,meta,members)
        report.append({"id":r["id"],"lieu":r["name"],"rarete":r["rarity"],"candidats":len(best),"photo":best[0]["file"] if best else "","rejets":json.dumps(why,ensure_ascii=False)})
        if best:allkept.append({**r,"lat":p["lat"],"lon":p["lon"],"candidates":best[:3],"v6_candidate_count":len(best)})
    csv_rows(out/"coverage.csv",report)
    write_json(out/"candidats-v6.json",allkept)
    rng=random.Random({"chapelle":202612171,"lac":202612172,"cascade":202612173}[family])
    pool=sorted(allkept,key=lambda r:r["id"])
    sample=rng.sample(pool,min(50,len(pool)))
    sample_ids={r["id"] for r in sample}
    notable=[r for r in pool if r["rarity"] in ("remarquable","exceptionnelle")]
    audit=sample+sorted([r for r in notable if r["id"] not in sample_ids],key=lambda r:(r["rarity"],r["name"].casefold(),r["id"]))
    selected=[{"numero":i+1,**r,"sondage":r["id"] in sample_ids} for i,r in enumerate(audit)]
    write_json(out/"audit-selection.json",selected)
    counts=lambda rs:dict(collections.Counter(r["rarity"] for r in rs))
    summary={"family":family,"frozen_places":len(allrows),"v4_candidate_places":len(original),"v6_candidate_places":len(allkept),"v6_candidates_by_rarity":counts(allkept),"survey_size":len(sample),"notable_audit_size":len(notable),"total_audit_unique":len(selected),"survey_method":"uniform random without replacement; selected before thumbnails","visual_validated":0,"published":0}
    assert len(selected)==len({r["id"] for r in selected})
    write_json(out/"summary.json",summary)
    print("FAMILY_V6_METADATA",json.dumps(summary),flush=True)
    return selected,summary

def review(family,selected,summary,out):
    cache=out/"cache";cache.mkdir(exist_ok=True)
    rows=[];photo_pause=False;commune_pause=False
    for r in selected:
        c=r["candidates"][0];loc="Commune non déterminée";insee="";loc_err="";img_err="";dest=None
        if r.get("commune_known"):
            loc,insee=r["commune_known"],r.get("code_insee_known","")
        elif not commune_pause:
            try:loc,insee=commune(r)
            except Exception as e:
                loc_err=str(e)
                if getattr(e,"code",None) in (429,503):commune_pause=True
        else:loc_err="service commune temporairement indisponible"
        if not photo_pause:
            try:dest=fetch(c,cache)
            except Exception as e:
                img_err=str(e)
                if getattr(e,"code",None) in (429,503):photo_pause=True
        else:img_err="service image temporairement indisponible"
        rows.append({"numero":r["numero"],"categorie":r.get("type",family),"passage":r.get("passage","premier"),"ancienne_photo":r.get("ancienne_photo",""),"id":r["id"],"lieu":r["name"],"commune":loc,"code_insee":insee,"rarete":r["rarity"],"sondage":r["sondage"],"lat":r["lat"],"lon":r["lon"],"pageid":str(c["pageid"]),"fichier":c["file"],"commons":c["page"],"licence":c["licence"],"license_url":c["license_url"],"auteur":html.unescape(re.sub("<[^>]+>","",c["artist"])),"largeur_px":c["width"],"hauteur_px":c["height"],"score":c["score"],"source_principale":"Lien direct OSM/Wikidata" if c.get("direct_link") else "Catégorie exacte" if c.get("exact_category") else "Distance et identité typée","vignette":str(dest.relative_to(out)) if dest else "","erreur_vignette":img_err,"erreur_commune":loc_err,"verdict":"","motif":"","commentaire":""})
        if len(rows)%10==0 or len(rows)==len(selected):
            csv_rows(out/"grille-controle.csv",rows)
            print("FAMILY_AUDIT_PROGRESS",family,len(rows),len(selected),"images",sum(bool(r["vignette"]) for r in rows),flush=True)
    pages=math.ceil(len(rows)/50)
    W,H=2160,3000;mx=32;gap=10;cw=(W-2*mx-4*gap)//5;ch=284
    title=ImageFont.truetype(BOLD,38);header=ImageFont.truetype(FONT,24);name=ImageFont.truetype(BOLD,23);city=ImageFont.truetype(FONT,21)
    for pidx in range(pages):
        im=Image.new("RGB",(W,H),"#f7f6f1");d=ImageDraw.Draw(im)
        label={"chapelles-classiques":"Chapelles classiques restantes","rattrapage-et-panoramas":"Dernier rattrapage et panoramas"}.get(family,family.capitalize()+"s")
        d.text((mx,20),f"CIMES — {label} | Audit V6",font=title,fill="#183d30")
        d.text((mx,66),f"Planche {pidx+1}/{pages} • {pidx*50+1}–{min((pidx+1)*50,len(rows))} sur {len(rows)} | S = sondage ; R = remarquable ; E = exceptionnelle",font=header,fill="#48564e")
        for j,r in enumerate(rows[pidx*50:(pidx+1)*50]):
            x=mx+(j%5)*(cw+gap);y=112+(j//5)*(ch+3)
            d.rounded_rectangle((x,y,x+cw,y+ch),radius=10,fill="#ffffff",outline="#d7ddd7")
            box=(x+6,y+6,x+cw-6,y+191);d.rectangle(box,fill="#e8e9e3")
            if r["vignette"]:
                with Image.open(out/r["vignette"]) as src: pic=ImageOps.contain(src,(box[2]-box[0],box[3]-box[1]))
                im.paste(pic,(box[0]+(box[2]-box[0]-pic.width)//2,box[1]+(box[3]-box[1]-pic.height)//2))
            else:d.text((x+15,y+80),"IMAGE MANQUANTE",font=city,fill="#a04436")
            badge=("S " if r["sondage"] else "")+{"classique":"C","remarquable":"R","exceptionnelle":"E"}[r["rarete"]]
            lines=wrap(d,f"{r['numero']:03d} [{badge}] {r['lieu']}",name,cw-16)
            for k,line in enumerate(lines[:2]):d.text((x+8,y+197+25*k),ellipsize(d,line+("…" if k==1 and len(lines)>2 else ""),name,cw-16),font=name,fill="#183d30")
            d.text((x+8,y+252),ellipsize(d,r["commune"],city,cw-16),font=city,fill="#48564e")
        im.save(out/f"planche-{pidx+1:02d}.jpg",quality=92,subsampling=0)
    summary.update({"images":sum(bool(r["vignette"]) for r in rows),"communes_resolved":sum(bool(r["code_insee"]) for r in rows),"sheets":pages})
    write_json(out/"summary.json",summary)
    (out/"README.txt").write_text("Audit de la famille sur les candidats V6 retenus ; les premières lignes marquées sondage=True constituent le seul échantillon aléatoire (50 au plus si pool inférieur). Les autres lignes complètent le contrôle exhaustif des remarquables et exceptionnelles. Aucune substitution. Indiquer correct / incorrect / incertain dans grille-controle.csv. Incertain ou image manquante = non retenu. Les références et licences sont déjà vérifiées, les identités restent à contrôler. Aucun candidat publié.",encoding="utf-8")
    if family in ("chapelles-classiques","rattrapage-et-panoramas"):
        (out/"README.txt").write_text("Contrôle humain complet de cette sélection figée. Il ne s’agit pas d’un nouveau sondage. La colonne passage précise premier contrôle ou deuxième candidat (rattrapage unique). Reporter correct / incorrect / incertain dans grille-controle.csv. Rien de publié.",encoding="utf-8")
    print("FAMILY_V6_AUDIT",json.dumps(summary),flush=True)
    assert summary["images"]==summary["total_audit_unique"],"Incomplete thumbnails, do not substitute"

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--family",choices=list(TYPES),required=True)
    for k in ("results","plan","out"):parser.add_argument("--"+k,type=pathlib.Path,required=True)
    parser.add_argument("--dry-run",action="store_true")
    a=parser.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    fixtures()
    selected,summary=prepare(a.family,a.results,a.plan,a.out)
    if not a.dry_run:review(a.family,selected,summary,a.out)
if __name__=="__main__":main()
