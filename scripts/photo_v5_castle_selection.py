"""Castle-specific offline reranking of the saved V4 candidate evidence.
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
def norm(s):
    return " ".join(re.findall(r"[a-z0-9]+",unicodedata.normalize("NFKD",str(s or "").lower()).encode("ascii","ignore").decode()))
def words(s):
    return set(norm(s).split())-STOP
def rank(name,locality,title,cats,exact,edge):
    title=norm(title);cats=[norm(c) for c in cats];exact=norm(exact)
    city=words(re.sub(r"\s*\(\d[\w]*\)\s*$","",locality))
    original=words(name)-TYPE_WORDS
    distinct=original-city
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
    assert rank("Château de Bétous","Bétous (32)","BETOUS (1).jpg",["Bétous"],None,{"distance_m":26})[0] is None
    assert rank("Château de Bétous","Bétous (32)","Château de Bétous.jpg",[],None,{"distance_m":26})[0]
    assert rank("Château de Bétous","Bétous (32)","Église de Bétous.jpg",["Châteaux de Bétous"],"Château de Bétous",None)[0] is None
    assert rank("Château de Villarlong","Villarzel-Cabardès (11)","Église Saint-Pierre de Villarlong.jpg",[],None,None)[0] is None
    assert rank("Château de Nanteuil","Nanteuil (60)","Détail des colonnes du château de Nanteuil.jpg",[],None,None)[0] is None
    assert rank("Château de Frazé","Frazé (28)","Château de Frazé.jpg",[],None,{"distance_m":170})[0][0]<rank("Château de Frazé","Frazé (28)","Château de Frazé.jpg",[],None,{"distance_m":20})[0][0]
    assert rank("Château du Peux","Jouac (87)","Le Peux castle in Jouac.jpg",[],None,None)[0]
    assert rank("Château de Bétous","Bétous (32)","DSC_1234.jpg",["Château de Bétous"],"Château de Bétous",None)[0]
    assert rank("Château de Frazé","Frazé (28)","Château de Frazé.jpg",["Églises du département"],None,None)[0] is None
    print("CASTLE_V5_FIXTURES_OK",flush=True)

def main():
    a=argparse.ArgumentParser()
    for k in ("results","plan","output"):a.add_argument("--"+k,type=pathlib.Path,required=True)
    a=a.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    fixtures()
    rows=json.loads((a.results/"results.json").read_text())
    meta=json.loads((a.results/"metadata.json").read_text())
    members=json.loads((a.results/"category-members.json").read_text())
    plan={r["id"]:r for r in json.loads(a.plan.read_text())}
    original=sorted([r for r in rows if r["candidates"]],key=lambda r:r["id"])
    assert len(original)==868,len(original)
    excluded={r["id"] for r in random.Random(OLD_SEED).sample(original,50)}
    pool=[r for r in original if r["id"] not in excluded]
    random.Random(NEW_SEED).shuffle(pool)
    selected=[];diagnostic=[];reject=collections.Counter()
    def checkpoint():
        (a.output/"selection.json").write_text(json.dumps(selected,ensure_ascii=False,indent=2))
        (a.output/"selection-diagnostics.json").write_text(json.dumps(diagnostic,ensure_ascii=False,indent=2))
        summary={"seed":NEW_SEED,"old_sample_excluded":len(excluded),"eligible_raw_pool":len(pool),"screened":len(diagnostic),"selected":len(selected),"metadata_screening_yield":len(selected)/len(diagnostic) if diagnostic else None,"rejection_reasons":dict(reject),"visual_validated":0,"published":0}
        (a.output/"selection-summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2))
        print("CASTLE_V5_SELECTION",json.dumps(summary),flush=True)
    for r in pool:
        p=plan[r["id"]]
        try:locality,insee=commune(p)
        except Exception as e:
            diagnostic.append({"id":r["id"],"error":str(e)})
            checkpoint();raise
        if not insee:
            diagnostic.append({"id":r["id"],"reason":"commune_unresolved"})
            reject["commune_unresolved"]+=1;continue
        best,reasons=candidates(p,r,meta,members,locality);reject.update(reasons)
        diagnostic.append({"id":r["id"],"name":r["name"],"commune":locality,"accepted_candidates":len(best),"candidate_rejections":reasons,"chosen":best[0]["pageid"] if best else None,"old_first":r["candidates"][0]["pageid"],"alternatives":best[:5]})
        if best:
            selected.append({**r,"commune":locality,"code_insee":insee,"candidates":best[:5]})
        if len(diagnostic)%10==0:checkpoint()
        if len(selected)==50:break
    checkpoint()
    assert len(selected)==50,"Insufficient screened candidates; do not lower requirements"
    assert not excluded.intersection(r["id"] for r in selected)
if __name__=="__main__":main()
