"""Independent visual sample of exactly 50 top-ranked castle candidates.
Never replace a failed or questionable download with a different candidate."""
import argparse,collections,csv,hashlib,html,io,json,pathlib,random,re,time,urllib.error,urllib.parse,urllib.request
from PIL import Image,ImageOps,ImageDraw,ImageFont
SEED=20261216
UA="CIMES-PhotoAudit/4.0 (https://github.com/AntoineRnd/cimes-donnees; visual verification)"
FONT="/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
def get(url,limit=15_000_000):
    for attempt in range(2):
        try:
            time.sleep(.8)
            with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":UA}),timeout=25) as r:
                body=r.read(limit+1)
                if len(body)>limit:raise ValueError("Response exceeds size limit")
                return body
        except urllib.error.HTTPError as e:
            if e.code not in (429,503) or attempt:raise
            delay=e.headers.get("Retry-After","60")
            delay=max(60,int(delay)) if delay.isdigit() else 60
            if delay>120:raise
            time.sleep(delay)
def thumb_url(url):
    u=urllib.parse.urlparse(url)
    assert u.hostname=="upload.wikimedia.org" and u.path.startswith("/wikipedia/commons/")
    base=u.path.removeprefix("/wikipedia/commons/")
    name=base.split("/")[-1]
    return "https://upload.wikimedia.org/wikipedia/commons/thumb/"+base+"/500px-"+name
def commune(row):
    params=urllib.parse.urlencode({"lat":row["lat"],"lon":row["lon"],"fields":"nom,code,codeDepartement"})
    url="https://geo.api.gouv.fr/communes?"+params
    j=json.loads(get(url,1_000_000))
    if len(j)!=1:return "Commune non déterminée",None
    return j[0]["nom"]+" ("+j[0]["codeDepartement"]+")",j[0]["code"]
def wrap(draw,text,font,maxwidth):
    words=str(text).split()
    out=[];line=""
    for word in words:
        trial=(line+" "+word).strip()
        if draw.textlength(trial,font=font)>maxwidth and line:
            out.append(line);line=word
        else:line=trial
    if line:out.append(line)
    return out
def main():
    p=argparse.ArgumentParser()
    for k in ("results","plan","output"):p.add_argument("--"+k,type=pathlib.Path,required=True)
    p.add_argument("--preselected",action="store_true")
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    (a.output/"vignettes").mkdir(exist_ok=True)
    pool=sorted([r for r in json.loads(a.results.read_text()) if r["candidates"]],key=lambda r:r["id"])
    if a.preselected:
        assert len(pool)==50
        selected=json.loads(a.results.read_text())
    else:
        assert len(pool)==868
        selected=random.Random(SEED).sample(pool,50)
    plan={r["id"]:r for r in json.loads(a.plan.read_text())}
    rows=[];images={}
    image_service_paused=False;commune_service_paused=False
    for i,r in enumerate(selected,1):
        p=plan[r["id"]];c=r["candidates"][0]
        source=[]
        if c.get("spatial"):source.append("Coordonnées à "+str(c["spatial"]["distance_m"])+" m ("+c["spatial"]["coordinate_type"]+")")
        if c.get("exact_category"):source.append("Catégorie OSM exacte : "+c["exact_category"])
        if c.get("title_match"):source.append("Nom dans le titre")
        if c.get("category_match"):source.append("Nom dans une catégorie")
        row={"numero":i,"id":r["id"],"lieu":r["name"],"rarete":r["rarity"],"commune":"Commune non déterminée","code_insee":None,"lat":p["lat"],"lon":p["lon"],"fichier":c["file"],"source_rapprochement":" ; ".join(source),"commons":c["page"],"licence":c["licence"],"license_url":c["license_url"],"auteur":html.unescape(re.sub("<[^>]+>","",c["artist"])),"score":c["score"],"vignette":None,"erreur_vignette":None,"erreur_commune":None,"verdict":"","motif":""}
        row.update({"largeur_px":c.get("width"),"hauteur_px":c.get("height"),"taille_octets":c.get("size"),"mime":c.get("mime"),"source_principale":"Catégorie exacte" if c.get("exact_category") else "Distance + identité typée","indice_titre":c.get("title_match"),"indice_categorie":c.get("category_match"),"distance_m":(c.get("spatial") or {}).get("distance_m"),"type_coordonnees":(c.get("spatial") or {}).get("coordinate_type"),"categorie_osm_exacte":c.get("exact_category"),"pageid":c.get("pageid"),"critere_lieu":"","critere_photo":"","critere_vue_ensemble":"","critere_qualite":"","critere_licence":"","commentaire":""})
        if a.preselected:
            row["commune"],row["code_insee"]=r["commune"],r["code_insee"]
        elif not commune_service_paused:
            try:row["commune"],row["code_insee"]=commune(p)
            except Exception as e:
                row["erreur_commune"]=str(e)
                if getattr(e,"code",None) in (429,503):commune_service_paused=True
        else:row["erreur_commune"]="service temporairement indisponible"
        if not image_service_paused:
            try:
                raw=get(thumb_url(c["url"]))
                im=ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
                im.thumbnail((680,440))
                dest=a.output/"vignettes"/f"{i:02d}.jpg";im.save(dest,quality=90)
                row["vignette"]=str(dest.relative_to(a.output));images[i]=im
            except Exception as e:
                row["erreur_vignette"]=str(e)
                if getattr(e,"code",None) in (429,503):image_service_paused=True
        else:row["erreur_vignette"]="service temporairement indisponible"
        rows.append(row)
        print("VISUAL_SAMPLE",i,row["lieu"],row["commune"],bool(row["vignette"]),flush=True)
        (a.output/"manifest.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2))
    with (a.output/"grille-controle.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys(),delimiter=";");writer.writeheader();writer.writerows(rows)
    fonts={k:ImageFont.truetype(v,size) for k,v,size in (("title",BOLD,36),("heading",BOLD,25),("label",FONT,20),("small",FONT,17),("foot",FONT,19))}
    W,H=1800,2510;mx=46;gap=24;cw=(W-2*mx-gap)//2;ch=445
    for page in range(5):
        im=Image.new("RGB",(W,H),"#f7f6f1");draw=ImageDraw.Draw(im)
        draw.text((mx,26),"CIMES  /  Contrôle photographique",font=fonts["title"],fill="#183d30")
        draw.text((mx,77),f"Châteaux V5  |  Planche {page+1}/5  |  50 candidats filtrés, nouveaux lieux" if a.preselected else f"Châteaux  |  Planche {page+1}/5  |  Échantillon aléatoire : 50 sur 868  |  Photo n° 1 par lieu",font=fonts["foot"],fill="#4b5953")
        for idx,r in enumerate(rows[page*10:(page+1)*10]):
            x=mx+(idx%2)*(cw+gap);y=132+(idx//2)*(ch+12)
            draw.rounded_rectangle((x,y,x+cw,y+ch),radius=15,fill="white",outline="#d7ddd7",width=2)
            draw.text((x+14,y+10),f"{r['numero']:02d}  {r['lieu'][:80]}",font=fonts["heading"],fill="#183d30")
            draw.text((x+15,y+42),r["commune"][:95]+"  |  "+r["id"],font=fonts["label"],fill="#48564e")
            box=(x+14,y+76,x+cw-14,y+315)
            draw.rectangle(box,fill="#ecede8")
            if r["numero"] in images:
                pic=ImageOps.contain(images[r["numero"]],(box[2]-box[0],box[3]-box[1]))
                im.paste(pic,(box[0]+(box[2]-box[0]-pic.width)//2,box[1]+(box[3]-box[1]-pic.height)//2))
            else:draw.text((x+30,y+180),"VIGNETTE INDISPONIBLE — ne pas noter comme correcte",font=fonts["label"],fill="#86534b")
            lines=wrap(draw,r["source_rapprochement"],fonts["small"],cw-30)[:3]
            for k,line in enumerate(lines):draw.text((x+15,y+323+21*k),line,font=fonts["small"],fill="#48564e")
            draw.text((x+15,y+391),r["rarete"]+"  |  "+r["licence"]+"  |  Score "+str(r["score"]),font=fonts["small"],fill="#48564e")
            draw.text((x+15,y+414),"Verdict : correct / incorrect / incertain",font=fonts["small"],fill="#183d30")
        draw.text((mx,H-32),"Sources et crédits complets : grille-controle.csv. Ne pas considérer une photo candidate comme validée.",font=fonts["foot"],fill="#48564e")
        im.save(a.output/f"planche-{page+1:02d}.png")
    summary={"seed":SEED,"pool":len(pool),"sample":len(rows),"images":len(images),"communes_resolved":sum(bool(r["code_insee"]) for r in rows),"visual_validated":0,"target":48,"method":"uniform random draw of 50 distinct eligible place IDs, top-ranked candidate only"}
    if a.preselected:summary.update({"seed":20261217,"method":"fixed new sample of 50 metadata-screened candidates; selection yield is reported separately","pool":None})
    (a.output/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2))
    (a.output/"README.txt").write_text("Audit indépendant de 50 châteaux sur 868 candidats (graine 20261216). La première photo classée est contrôlée, sans remplacement. Pour chaque numéro : bon lieu identifiable, vue extérieure pertinente, qualité suffisante. Noter correct / incorrect / incertain. Pour atteindre 95 % observés, il faut au moins 48 corrects sur 50 ; cela ne prouve pas une précision nationale de 95 %. Source, auteur et licence dans la grille CSV. Les vignettes sont des photos Commons réelles. Toute vignette manquante doit rester non évaluée.\n",encoding="utf-8")
    if a.preselected:
        (a.output/"README.txt").write_text("Audit V5 : 50 nouveaux lieux après filtrage des métadonnées. Aucun des 50 anciens lieux. La sélection est figée avant téléchargement ; aucune substitution. Les candidats sont non validés. Contrôler identité, vraie photo, vue d’ensemble, qualité et licence. Incertains = non corrects. Seuil 48/50 ; couverture séparée dans selection-summary.json. Aucun déploiement.\n",encoding="utf-8")
    print("VISUAL_SAMPLE_SUMMARY",json.dumps(summary),flush=True)
    assert len(images)==50,"Incomplete thumbnails: keep same sample, do not replace"
    assert summary["communes_resolved"]==50,"Incomplete commune lookup: preserve evidence"
if __name__=="__main__":main()
