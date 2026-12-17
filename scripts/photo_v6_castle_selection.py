"""V6 castle-specific offline reranking of frozen V4 evidence.
Only the commune labels and the final thumbnails need network access.
No publishing. Metadata screening is not a visual validation.
"""
import argparse,collections,json,pathlib,random,re,unicodedata
from photo_v4_castle_review import commune
from photo_v4_join_pilot import licence,photo_name

OLD_SEED=20261216
NEW_SEED=20261217
TYPE=re.compile(r"\b(?:chateaux?|chateaun|castles?|castel|casteth|manoirs?|manors?|tours?|towers?|forts?|forteresses?|logis|donjons?|citadelles?|palais|palaces?|maisons? seigneuriales?|hotels? particuliers?)\b")
BAD=re.compile(r"\b(?:eglises?|chapelles?|church(?:es)?|chapels?|presbyteres?|rector(?:y|ies)|mairies?|town halls?|jardins?|gardens?|routes?|roads?|rues?|streets?|portes?|doorways?|doors?|colonnes?|columns?|statues?|panneaux?|signboards?|interieurs?|interiors?|details?|fenetres?|windows?|niches?|blasons?|maps?|cartes?|plans?|gravures?|paintings?|logos?|plaques?)\b")
STOP=set("de du des le la les l d un une au aux en a the of in sur sous et saint sainte st ste".split())
TYPE_WORDS=set("chateau chateaux chateaun castle castles castel casteth manoir manoirs manor manors tour tours tower towers fort forts forteresse forteresses logis donjon donjons citadelle citadelles palais palace palaces maison maisons seigneuriale seigneuriales hotel hotels particulier particuliers".split())
BAD_TITLE=re.compile(r"\b(?:halls?|lobb(?:y|ies)|salons?|chemins?|paths?|parcs?|parks?|allees?|playgrounds?|aires? de jeux|centres? (?:commercial(?:e|es|s)?|commerciaux)|shopping cent(?:er|re)s?|corniches?|balcons?|balcon(?:y|ies)|portails?|gates?|grilles?|entrees?|entrances?|vue vers|depuis|view from|view towards?|boites? (?:a|aux) livres?|pigeonniers?|communs?|piscines?|chais?|barriques?|cartes? postales?|archives?|ad|escaliers?|staircases?|stairways?|postcards?|expositions?|librar(?:y|ies)|bibliotheques?|festivals?|belvederes?|dependances?|salles?)\b")
def norm(s):
    # Split camelCase before case folding; also handle digit/letter transitions.
    s=str(s or "")
    s=re.sub(r"(?<=[a-zà-öø-ÿ])(?=[A-ZÀ-ÖØ-Þ])"," ",s)
    s=re.sub(r"(?<=[A-ZÀ-ÖØ-Þ])(?=[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ])"," ",s)
    s=re.sub(r"(?<=\d)(?=[A-Za-z])|(?<=[A-Za-z])(?=\d)"," ",s)
    return " ".join(re.findall(r"[a-z0-9]+",unicodedata.normalize("NFKD",s.lower()).encode("ascii","ignore").decode()))
def words(s):
    return set(norm(s).split())-STOP
def rank(name,locality,title,cats,exact,edge):
    title=norm(title);cats=[norm(c) for c in cats];exact=norm(exact)
    city=words(re.sub(r"\s*\(\d[\w]*\)\s*$","",locality))
    original=words(name)-TYPE_WORDS
    distinct=original-city
    if BAD_TITLE.search(title):
        return None,"new_title_exclusion"
    if BAD.search(title) or any(BAD.search(c) for c in cats) or BAD.search(exact):
        return None,"conflicting_subject_or_detail"
    # A generic place name is never sufficient on its own. Type and identity
    # must occur together, or a linked exact subject category must be typed.
    linked=bool(exact and TYPE.search(exact))
    title_type=bool(TYPE.search(title))
    if not (title_type or linked):
        return None,"no_type_in_title_or_linked_category"
    targets=distinct or original
    title_id=bool(targets and targets<=words(title))
    cat_id=any(targets and targets<=words(c) and TYPE.search(c) for c in cats)
    if not (linked or (title_type and (title_id or cat_id))):
        return None,"identity_unconfirmed"
    score=70*linked+40*(title_type and title_id)+18*bool(cat_id)
    if distinct and title_id:score+=15
    if edge:
        d=float(edge["distance_m"])
        score+=20*max(0,1-d/250)
        if edge.get("coordinate_type")=="object":score+=5
        if d>150:score-=30+min(20,(d-150)/5)
    return (round(score,3),title_id,bool(cat_id),distinct),None

def candidates(p,r,meta,members,locality):
    edges={str(e["pageid"]):e for e in p["nearby"]}
    links=collections.defaultdict(list)
    for cat in r.get("categories",[]):
        for k in members.get(cat,{}).get("files",{}):
            links[str(k)].append(cat)
    rejected=collections.Counter();valid=[]
    for k in sorted(set(edges)|set(links),key=int):
        m=meta.get(k,{})
        if not m.get("complete"):
            rejected["metadata_unavailable"]+=1;continue
        pg=m.get("page") or {}
        if pg.get("ns")!=6 or not pg.get("imageinfo") or not photo_name(pg.get("title","")):
            rejected["not_photo"]+=1;continue
        ii=pg["imageinfo"][0];rights=licence(ii.get("extmetadata",{}))
        if not rights:
            rejected["licence_unconfirmed"]+=1;continue
        if min(ii.get("width",0),ii.get("height",0))<400 or ii.get("mime") not in ("image/jpeg","image/png","image/webp") or not ii.get("url") or not ii.get("descriptionurl"):
            rejected["technical_quality_hold"]+=1;continue
        cats=[c["title"].removeprefix("Category:") for c in pg.get("categories",[])]
        exact=next((c for c in sorted(links[k]) if TYPE.search(norm(c))),None)
        ev,reason=rank(r["name"],locality,pg["title"],cats,exact,edges.get(k))
        if reason:
            rejected[reason]+=1;continue
        score,tm,cm,distinct=ev
        valid.append({"pageid":k,"file":pg["title"].removeprefix("File:"),"score":score,"title_match":tm,"category_match":cm,"exact_category":exact,"spatial":edges.get(k),"page":ii["descriptionurl"],"url":ii["url"],"width":ii["width"],"height":ii["height"],"size":ii.get("size"),"mime":ii["mime"],"distinct_name":sorted(distinct),"commons_categories":cats,**rights,"status":"candidate_pending_visual_review"})
    return sorted(valid,key=lambda c:(-c["score"],-min(c["width"],c["height"]),int(c["pageid"]))),dict(rejected)

def fixtures():
    assert rank("Manoir de Mebzon","Juvigny Val d'Andaine (61)","FranceNormandieSeptForgesManoirMebzon.jpg",[],None,None)[0]
    assert rank("Le Bas Plessis","Chaudron-en-Mauges (49)","W1666-ChaudronEM BasPlessis ChateauEmpire 83171.JPG",[],None,None)[0]
    for title in ("Gallery Hall Château de Tusey.jpg","Château de Tusey balcon.jpg","Portail Château de Tusey.jpg","Vue vers château de Tusey.jpg","Centre commercial Château de Tusey.jpg","Chemin Château de Tusey.jpg"):
        assert rank("Château de Tusey","Vaucouleurs (55)",title,[],None,None)[1]=="new_title_exclusion",title
    assert rank("Château de Tusey","Vaucouleurs (55)","Tusey château.JPG",[],None,None)[0]
    assert rank("Château de Tusey","Vaucouleurs (55)","Tusey château.JPG",["Parcs du département"],None,None)[0], "New title-only exclusions must not exclude broad category"
    for title in ("Pigeonnier au Château de Tusey.jpg","Château de Tusey - boîte à livres.jpg","Château de Tusey piscine.jpg","Château de Tusey AD 55.jpg","Château de Tusey escalier.jpg"):
        assert rank("Château de Tusey","Vaucouleurs (55)",title,[],None,None)[1]=="new_title_exclusion",title
    print("CASTLE_V6_FIXTURES_OK",flush=True)
