"""Last bounded visual audit: no candidate discovery, mutate no catalogue."""
import argparse, csv, json, pathlib, re, urllib.parse, urllib.request, urllib.error, time, io, hashlib, collections
from PIL import Image,ImageOps,ImageDraw,ImageFont
ROOT=pathlib.Path(__file__).resolve().parents[1]
def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding="utf-8")
def font(n,bold=False):return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans"+("-Bold" if bold else "")+".ttf",n)
def thumb(r,cache):
 p=cache/(str(r["pageid"])+".jpg")
 if p.exists():return p
 u=urllib.parse.urlparse(r["photo_url"])
 assert u.hostname=="upload.wikimedia.org" and u.path.startswith("/wikipedia/commons/")
 name=u.path.rsplit("/",1)[1]
 if r["largeur_px"]<=500:url=urllib.parse.urlunparse((u.scheme,u.netloc,u.path,"","",""))
 else:
  base=u.path.removeprefix("/wikipedia/commons/")
  url="https://upload.wikimedia.org/wikipedia/commons/thumb/"+base+"/500px-"+name
  if name.lower().endswith((".tif",".tiff",".svg")):url+=".jpg" if not name.lower().endswith(".svg") else ".png"
 for i in range(2):
  try:
   time.sleep(.8)
   with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"CIMES-PhotoAudit/7.1 (https://github.com/AntoineRnd/cimes-donnees; visual verification of fixed Commons files)"}),timeout=30) as resp:
    raw=resp.read(15_000_001)
   assert len(raw)<=15_000_000
   im=ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
   im.thumbnail((680,500));im.save(p,quality=92);return p
  except urllib.error.HTTPError as e:
   if e.code not in (429,503) or i:raise
   retry=e.headers.get("Retry-After","60");delay=max(60,int(retry)) if retry.isdigit() else 60
   if delay>120:raise
   time.sleep(delay)
  except (TimeoutError,urllib.error.URLError):
   if i:raise
   time.sleep(8)
def line(draw,t,f,w):
 t=" ".join(str(t).split())
 if draw.textlength(t,font=f)<=w:return t
 while t and draw.textlength(t+"…",font=f)>w:t=t[:-1]
 return t+"…"
def sheet(rows,path,title,cols=5,nrows=10,crop=False):
 cw,ch=520,385;gap=10;mx=20
 W=2*mx+cols*cw+(cols-1)*gap;H=100+nrows*ch+(nrows-1)*gap+mx
 im=Image.new("RGB",(W,H),"#f5f4ed");d=ImageDraw.Draw(im);d.text((mx,20),title,font=font(34,True),fill="#193d32")
 for i,r in enumerate(rows):
  x=mx+(i%cols)*(cw+gap);y=100+(i//cols)*(ch+gap);d.rectangle((x,y,x+cw,y+ch),fill="white")
  d.text((x+10,y+9),line(d,f"{r['numero']:03d} • {r['nom']}",font(20,True),cw-20),font=font(20,True),fill="#183d30")
  pic=path.parent/r["vignette"] if r.get("vignette") else None
  if pic and pic.exists():
   source=Image.open(pic).convert("RGB")
   if crop:
    square=ImageOps.fit(source,(220,220),centering=(.5,.5));orig=ImageOps.contain(source,(cw-242,220))
    im.paste(orig,(x+8,y+46+(220-orig.height)//2));im.paste(square,(x+cw-230,y+46))
    d.text((x+14,y+270),"Original",font=font(16),fill="black");d.text((x+cw-230,y+270),"Carré centré (aperçu)",font=font(16),fill="black")
   else:
    v=ImageOps.contain(source,(cw-20,252));im.paste(v,(x+(cw-v.width)//2,y+40+(252-v.height)//2))
  else:d.text((x+20,y+135),"VIGNETTE ABSENTE — NE PAS VALIDER",font=font(18,True),fill="#9b241a")
  for j,txt in enumerate((r["fichier"],f"{r['licence']} | {r['largeur_px']} × {r['hauteur_px']} | {r['id']}",r["auteur"])):
   d.text((x+10,y+300+j*24),line(d,txt,font(17),cw-20),font=font(17),fill="#263b32")
 im.save(path,quality=92,subsampling=0)
def photos(part,out):
 inp=read(ROOT/"scripts/photo_final_review_inputs.json");base=ROOT/"data/photo-approved"
 if part=="special":
  rows=inp["exceptional"];prefix="exceptionnelles";crop_rows=[r for r in read(base/"lacs.json")["photos"] if r.get("recadrage")]
 else:
  allrows=read(base/"lacs-classiques-sondage.json")["photos"];assert len(allrows)==175
  start=int(part)*50;rows=allrows[start:start+50];prefix=f"lacs-planche-{int(part)+1:02d}";crop_rows=[]
 cache=out/"vignettes";cache.mkdir(parents=True,exist_ok=True)
 def fill(rows,start=0):
  paused=False
  for n,r in enumerate(rows,start+1):
   r["numero"]=n;r["verdict"]="";r["motif"]="";r["commentaire"]="";r["vignette"]="";r["erreur_vignette"]=""
   try:
    if paused:raise RuntimeError("Téléchargement suspendu après limitation explicite")
    r["vignette"]=str(thumb(r,cache).relative_to(out))
   except Exception as e:
    r["erreur_vignette"]=str(e)
    if getattr(e,"code",None) in (429,503):paused=True
   print(prefix,n,len(rows),r["vignette"] or r["erreur_vignette"],flush=True)
 def grid(rows,name):
  fields=list(dict.fromkeys(k for r in rows for k in r))
  with (out/name).open("w",encoding="utf-8-sig",newline="") as f:
   writer=csv.DictWriter(f,fieldnames=fields,delimiter=";");writer.writeheader();writer.writerows(rows)
 fill(rows,0 if part=="special" else int(part)*50);grid(rows,prefix+"-grille-controle.csv")
 if part=="special":
  sheet(rows,out/"exceptionnelles-planche.jpg","CIMES — 8 lieux, candidates existantes uniquement",cols=4,nrows=(len(rows)+3)//4)
  fill(crop_rows);grid(crop_rows,"recadrages-grille-controle.csv")
  sheet(crop_rows,out/"recadrages-planche.jpg","CIMES — vérifier le centrage des 3 recadrages",cols=3,nrows=1,crop=True)
 else:sheet(rows,out/(prefix+".jpg"),f"CIMES — lacs classiques {rows[0]['numero']} à {rows[-1]['numero']} • contrôle individuel")
 write(out/"bilan.json",{"expected":len(rows)+len(crop_rows),"rendered":sum(bool(r["vignette"]) for r in rows+crop_rows),"no_new_search":True})
 if any(not r["vignette"] for r in rows+crop_rows):raise SystemExit("Vignettes manquantes : ne pas valider")
def credits(out):
 base=ROOT/"data/photo-approved";photos=[r for p in base.glob("*.json") for r in read(p).get("photos",[])]
 assert len(photos)==1798
 failures=[];variants=collections.Counter()
 for r in photos:
  label=r.get("licence","");url=r.get("license_url","");parsed=urllib.parse.urlparse(url);path=parsed.path.rstrip("/")
  variants[label]+=1
  cc=parsed.hostname in ("creativecommons.org","www.creativecommons.org") and bool(re.fullmatch(r"/(?:licenses/(?:by|by-sa)/(?:1\.0|2\.0|2\.5|3\.0|4\.0)(?:/[a-z]{2}(?:-[a-z]{2})?)?(?:/deed(?:\.[a-z-]+)?|/legalcode(?:\.[a-z-]+)?)?|publicdomain/(?:zero|mark)/1\.0(?:/deed(?:\.[a-z-]+)?)?)",path,re.I))
  etalab=label=="Licence Ouverte" and parsed.hostname in ("www.etalab.gouv.fr","etalab.gouv.fr","www.data.gouv.fr","data.gouv.fr") and bool(re.search(r"licen[cs]e[-_/ ]ouverte|open[-_/ ]licen[cs]e",path,re.I))
  safe=bool(cc or etalab) and not re.search(r"\b(?:NC|ND)\b",label,re.I)
  if not (safe and r.get("auteur","").strip() and r.get("source_commons","").startswith("https://commons.wikimedia.org/") and r.get("photo_url")):failures.append({"id":r["id"],"licence":label,"url":url,"auteur":r.get("auteur"),"source":r.get("source_commons")})
 write(out/"credits.json",{"checked":len(photos),"licences":dict(variants),"failures":failures,"provisional":sum(r["validation"]=="accepted_by_family_sample_not_individually_reviewed" for r in photos),"crop_pending":sum(bool(r.get("recadrage")) for r in photos)})
 print("CREDITS",json.dumps(read(out/"credits.json"),ensure_ascii=False),flush=True)
 if failures:raise SystemExit("Credit/license exceptions to review")
def border(out):
 # IGN AdminExpress-based metropolitan polygon published on data.gouv.fr.
 import geopandas as gp
 from shapely.geometry import Point
 source="https://www.data.gouv.fr/api/1/datasets/r/6be08510-e007-412a-8575-bb0e67aedf7a"
 file=out/"metropole.gpkg"
 urllib.request.urlretrieve(source,file)
 g=gp.read_file(file).to_crs(2154);poly=g.geometry.union_all()
 pts=gp.GeoSeries([Point(r["lon"],r["lat"]) for r in read(ROOT/"scripts/photo_final_review_inputs.json")["border"]],crs=4326).to_crs(2154)
 rows=[]
 for r,p in zip(read(ROOT/"scripts/photo_final_review_inputs.json")["border"],pts):
  inside=poly.covers(p);dist=poly.boundary.distance(p)
  rows.append({**r,"inside_metropole":bool(inside),"distance_frontiere_m":round(dist,1),"decision":"à vérifier à la frontière" if dist<30 else ("en France" if inside else "hors de France")})
 write(out/"frontiere.json",{"source":source,"source_description":"Contours France - AdminExpress IGN, via data.gouv.fr","sha256":hashlib.sha256(file.read_bytes()).hexdigest(),"results":rows,"catalogue_modified":False})
 file.unlink();print("BORDER",json.dumps(rows,ensure_ascii=False),flush=True)
def main():
 p=argparse.ArgumentParser();p.add_argument("part");p.add_argument("--out",type=pathlib.Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
 if a.part=="credits":credits(a.out)
 elif a.part=="border":border(a.out)
 else:photos(a.part,a.out)
if __name__=="__main__":main()
