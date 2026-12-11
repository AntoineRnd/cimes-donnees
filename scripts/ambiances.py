#!/usr/bin/env python3
"""Ambiances géographiques CIMES : une ambiance par zone de territoire (cellule H3 de résolution 7, environ 5 km²).

Six ambiances : montagne, littoral, mediterranee, grande-ville, village, campagne.
Une seule classification sert aux trois usages : bandeau des cartes, choix de l'illustration, carte de territoire.

Sources (aucune n'est enregistrée dans le dépôt) :
  - contours des communes : Etalab, contours administratifs (GeoJSON, 100 m) ;
  - grille communale de densité INSEE à 7 niveaux + population : fichier « Liste des communes de France » (data.gouv.fr) ;
  - communes classées en zone de montagne (loi Montagne, Cerema / COG) ;
  - mer : polygones d'eau OpenStreetMap simplifiés (osmdata.openstreetmap.de) — océans et mers seulement, jamais les lacs ;
  - altitude des lieux du catalogue CIMES (sommets, cols, sites) (dossier « enrichi »).

Règles, dans cet ordre :
  1. littoral  : la mer est à moins de 2 km et couvre au moins 10 % du disque de 3 km autour du centre de la zone ; « mediterranee » si cette côte est méditerranéenne ;
  2. montagne  : commune classée totalement avec un lieu à 600 m ou plus à moins de 6 km, ou partiellement avec un lieu à 1 000 m ou plus à moins de 6 km,
                 ou un lieu à 1 200 m ou plus à moins de 6 km quelle que soit la commune ;
  3. grande-ville : grille INSEE 1 (grand centre urbain), ou 2 (centre urbain intermédiaire) avec au moins 30 000 habitants ;
  4. village   : grille INSEE 2 à 5 (centres intermédiaires, ceintures urbaines, petites villes, bourgs ruraux) ;
  5. campagne  : grille INSEE 6 ou 7 (rural à habitat dispersé ou très dispersé), et toute zone sans donnée.
Une zone sans commune (mer, étranger) n'est pas écrite.

Sortie : <sortie>/<tuile H3 res 5>.json = {"res": 7, "cells": {cellule: code}}, + index.json (version, sources, répartition).
Codes courts : m montagne, l littoral, med méditerranée, v grande ville, b village (bourg), c campagne.
"""
import argparse,csv,gzip,io,json,math,os,re,sys,zipfile,collections,datetime
import h3
CODES={"montagne":"m","littoral":"l","mediterranee":"med","grande-ville":"v","village":"b","campagne":"c"}
SEA_KM=2.0; PEAK_KM=6.0
def log(*a): print(*a,file=sys.stderr,flush=True)
def opener(p): return gzip.open(p,"rt",encoding="utf-8") if p.endswith(".gz") else open(p,encoding="utf-8")
def dist_km(a,b,c,d):
    return math.hypot((d-b)*111.32*math.cos(math.radians((a+c)/2)),(c-a)*110.54)
# ---------- entrées ----------
def load_communes(path):
    """GeoJSON des communes → [(code, [anneaux extérieurs en (lat, lon)], nom)]"""
    gj=json.load(opener(path));out=[]
    for f in gj["features"]:
        pr=f["properties"];code=str(pr.get("code") or pr.get("insee") or pr.get("INSEE_COM") or "")
        if code.startswith(("97","98")): continue  # périmètre métropolitain du catalogue des 22 régions
        g=f["geometry"];polys=g["coordinates"] if g["type"]=="MultiPolygon" else [g["coordinates"]]
        for poly in polys:
            out.append((code,[(y,x) for x,y in poly[0]],[[(y,x) for x,y in hole] for hole in poly[1:]],pr.get("nom","")))
    return out
def load_densite(path):
    """CSV (éventuellement .gz) : colonnes code_insee, grille_densite (1-7), population. Les noms de colonnes sont cherchés souplement."""
    f=opener(path);sample=f.read(4096);f.seek(0)
    dialect=csv.Sniffer().sniff(sample,delimiters=",;\t")
    rd=csv.DictReader(f,dialect=dialect)
    cols={c.lower():c for c in rd.fieldnames}
    def col(*names):
        for n in names:
            for k,v in cols.items():
                if k==n or k.endswith(n): return v
        raise SystemExit(f"colonne introuvable parmi {names} : {rd.fieldnames}")
    cc,cg,cp=col("code_insee","codgeo","code_commune_insee","code"),col("grille_densite","dens7","densite"),col("population","pmun","pop")
    out={}
    for r in rd:
        g=re.match(r"\s*(\d)",r.get(cg) or "")
        try: pop=int(float((r.get(cp) or "0").replace(" ","").replace(",",".")))
        except ValueError: pop=0
        out[r[cc].strip().zfill(5)]=(int(g.group(1)) if g else None,pop)
    return out
def load_montagne(path):
    """Liste des communes en zone de montagne (xlsx ou csv). Renvoie {code: 'T'|'P'} (totalement / partiellement)."""
    rows=[]
    if path.endswith(".xlsx"):
        import openpyxl
        wb=openpyxl.load_workbook(path,read_only=True,data_only=True)
        for ws in wb.worksheets:
            for r in ws.iter_rows(values_only=True): rows.append([("" if v is None else str(v)) for v in r])
    else:
        f=opener(path);first=f.readline();f.seek(0)
        rows=list(csv.reader(f,delimiter=";" if first.count(";")>first.count(",") else ","))
    out={}
    for r in rows:
        code=next((c.strip() for c in r if re.fullmatch(r"\s*(\d{5}|2[AB]\d{3})\s*",c)),None)
        if not code: continue
        txt=" ".join(r).lower()
        out[code]="P" if "partiel" in txt else "T"
    return out
def load_sea(path):
    """Polygones de mer (shapefile zippé, EPSG:4326 ou 3857). Renvoie une fonction distance_km(lat, lon) → distance à la mer (bornée)."""
    import shapefile
    from shapely.geometry import shape,Point
    from shapely.strtree import STRtree
    from shapely.ops import transform,nearest_points
    zf=zipfile.ZipFile(path);base=[n[:-4] for n in zf.namelist() if n.endswith(".shp")][0]
    rdr=shapefile.Reader(shp=io.BytesIO(zf.read(base+".shp")),shx=io.BytesIO(zf.read(base+".shx")),dbf=io.BytesIO(zf.read(base+".dbf")))
    merc="3857" in base
    def to_ll(x,y,z=None):
        if not merc: return x,y
        lon=x/6378137*180/math.pi;lat=(2*math.atan(math.exp(y/6378137))-math.pi/2)*180/math.pi;return lon,lat
    geoms=[]
    for s in rdr.iterShapes():
        x0,y0,x1,y1=s.bbox;lo0,la0=to_ll(x0,y0);lo1,la1=to_ll(x1,y1)
        if lo1<-6.5 or lo0>10.5 or la1<41 or la0>51.5: continue      # France métropolitaine et un peu autour
        g=shape(s.__geo_interface__)
        if merc: g=transform(lambda x,y,z=None:to_ll(x,y),g)
        geoms.append(g)
    tree=STRtree(geoms);log(f"mer : {len(geoms)} polygones autour de la France")
    def dist(lat,lon):
        p=Point(lon,lat);i=tree.nearest(p);g=geoms[i]
        if g.contains(p): d=0.0
        else:
            q=nearest_points(g,p)[0]
            d=dist_km(lat,lon,q.y,q.x)
        if d<=SEA_KM and sea_share(lat,lon,geoms,tree)<0.10: return None
        return d
    return dist

def sea_share(lat,lon,geoms,tree):
    """Mer ouverte: proportion du disque local de 3 km, sans double comptage."""
    from shapely.geometry import Point
    from shapely import affinity
    from shapely.ops import unary_union
    disk=affinity.scale(Point(lon,lat).buffer(1,32),3/(111.32*math.cos(math.radians(lat))),3/110.54,origin=(lon,lat))
    pieces=[geoms[int(i)].intersection(disk) for i in tree.query(disk)]
    return unary_union(pieces).area/disk.area if pieces else 0.0

def load_peaks(enrichi):
    """Lieux du catalogue dont l'altitude est connue (sommets, cols, sites) → liste (lat, lon, ele) et index par cellule H3 res 5."""
    idx=collections.defaultdict(list)
    for root,_,files in os.walk(enrichi):
        if not root.endswith("lieux"): continue
        for fn in files:
            if not fn.endswith(".json"): continue
            d=json.load(open(os.path.join(root,fn),encoding="utf-8"))
            for e in (d.get("elements") or []) if isinstance(d,dict) else []:
                if e.get("ele"): idx[h3.latlng_to_cell(e["lat"],e["lon"],5)].append((e["lat"],e["lon"],e["ele"]))
    return idx
def max_peak(idx,lat,lon,km=PEAK_KM):
    best=0
    for c in h3.grid_disk(h3.latlng_to_cell(lat,lon,5),1):
        for a,b,ele in idx.get(c,()):
            if ele>best and dist_km(lat,lon,a,b)<=km: best=ele
    return best
def is_med(lat,lon):
    # côte méditerranéenne : du Roussillon à la Côte d'Azur, et la Corse
    return (lat<43.9 and lon>2.9) or lon>8.3
# ---------- règle ----------
def classify(lat,lon,commune,dens,mont,sea_km,peak):
    if sea_km is not None and sea_km<=SEA_KM: return "mediterranee" if is_med(lat,lon) else "littoral"
    m=mont.get(commune)
    if (m=="T" and peak>=600) or (m=="P" and peak>=1000) or peak>=1200: return "montagne"
    g,pop=dens.get(commune,(None,0))
    if g==1 or (g==2 and pop>=30000): return "grande-ville"
    if g in (2,3,4,5): return "village"
    return "campagne"
def assign_communes(communes):
    """Privilégie la commune contenant le centre de la cellule, puis les
    polygones qui la recoupent (îles et caps). Ordre stable par code."""
    central={}; overlap={}
    for code,outer,holes,_ in sorted(communes,key=lambda row:row[0]):
        try:
            poly=h3.LatLngPoly(outer,*holes)
            center_cells=h3.polygon_to_cells(poly,7)
        except Exception:
            continue
        for c in center_cells: central.setdefault(c,code)
        try:
            cells=h3.h3shape_to_cells_experimental(poly,7,contain="overlap")
        except Exception:
            cells=center_cells
        if not cells:
            cells=[h3.latlng_to_cell(sum(p[0] for p in outer)/len(outer),sum(p[1] for p in outer)/len(outer),7)]
        for c in cells: overlap.setdefault(c,code)
    overlap.update(central)
    return overlap

def cover_catalogue(by_cell,communes,enrichi):
    """Couvre également les cellules de lieux réels absentes des contours
    simplifiés, sans inventer de coordonnées ni modifier le catalogue."""
    missing={}
    for root,dirs,files in os.walk(enrichi):
        dirs.sort()
        if not root.endswith("lieux"): continue
        for fn in sorted(files):
            if not fn.endswith(".json"): continue
            d=json.load(open(os.path.join(root,fn),encoding="utf-8"))
            for e in (d.get("elements") or []) if isinstance(d,dict) else []:
                lat,lon=e.get("lat"),e.get("lon")
                if not isinstance(lat,(int,float)) or not isinstance(lon,(int,float)): continue
                z=h3.latlng_to_cell(lat,lon,7)
                if z not in by_cell: missing.setdefault(z,(lat,lon))
    if not missing: return 0
    from shapely.geometry import Polygon,Point
    from shapely.strtree import STRtree
    geoms=[]; codes=[]
    for code,outer,holes,_ in sorted(communes,key=lambda row:row[0]):
        poly=Polygon([(lon,lat) for lat,lon in outer],
                     [[(lon,lat) for lat,lon in hole] for hole in holes])
        if not poly.is_empty:
            geoms.append(poly); codes.append(code)
    tree=STRtree(geoms)
    for z,(lat,lon) in missing.items():
        p=Point(lon,lat)
        i=tree.nearest(p)
        if i is not None: by_cell[z]=codes[i]
    return len(missing)

# ---------- programme ----------
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--communes",required=True);ap.add_argument("--densite",required=True);ap.add_argument("--montagne",required=True)
    ap.add_argument("--mer",required=True);ap.add_argument("--catalogue",required=True);ap.add_argument("--sortie",required=True)
    ap.add_argument("--verifier",default=None,help="fichier JSON de lieux témoins à contrôler")
    a=ap.parse_args()
    communes=load_communes(a.communes);log(f"communes : {len(communes)} polygones")
    dens=load_densite(a.densite);log(f"grille de densité : {len(dens)} communes")
    mont=load_montagne(a.montagne);log(f"zone de montagne : {len(mont)} communes")
    sea=load_sea(a.mer);peaks=load_peaks(a.catalogue)
    by_cell=assign_communes(communes)
    extra=cover_catalogue(by_cell,communes,a.catalogue)
    log("cellules de lieux ajoutées hors contours simplifiés :",extra)
    cells={};stats=collections.Counter()
    for c,code in by_cell.items():
        lat,lon=h3.cell_to_latlng(c)
        amb=classify(lat,lon,code,dens,mont,sea(lat,lon),max_peak(peaks,lat,lon))
        cells[c]=CODES[amb];stats[amb]+=1
    tiles=collections.defaultdict(dict)
    for c,v in cells.items(): tiles[h3.cell_to_parent(c,5)][c]=v
    os.makedirs(a.sortie,exist_ok=True)
    for t,d in tiles.items():
        with open(os.path.join(a.sortie,t+".json"),"w",encoding="utf-8") as f: json.dump({"res":7,"cells":d},f,separators=(",",":"))
    idx={"version":datetime.date.today().isoformat(),"res":7,"tuile_res":5,"codes":CODES,"zones":len(cells),
         "repartition":{k:v for k,v in stats.most_common()},"regles":"littoral (mer à 2 km), montagne, grande ville, village, campagne — voir scripts/ambiances.py",
         "sources":["Etalab contours administratifs (communes)","INSEE grille communale de densité à 7 niveaux","Communes en zone de montagne (loi Montagne)","OpenStreetMap, polygones de mer (osmdata.openstreetmap.de), ODbL","Catalogue CIMES (altitude des sommets)"]}
    json.dump(idx,open(os.path.join(a.sortie,"index.json"),"w",encoding="utf-8"),ensure_ascii=False,indent=1)
    log("répartition :",dict(stats))
    if a.verifier:
        name={v:k for k,v in CODES.items()};ko=0
        for w in json.load(open(a.verifier,encoding="utf-8")):
            got=name.get(cells.get(h3.latlng_to_cell(w["lat"],w["lon"],7)),"(hors zone)")
            ok=got in w["attendu"];ko+=not ok
            print(("OK    " if ok else "ÉCART ")+f'{w["lieu"]} : {got} (attendu : {" ou ".join(w["attendu"])})')
            if not ok:
                z=h3.latlng_to_cell(w["lat"],w["lon"],7)
                lat,lon=h3.cell_to_latlng(z); code=by_cell.get(z)
                print(f"  diagnostic {z}, commune={code}, grille={dens.get(code)}, montagne={mont.get(code)}, sommet max={max_peak(peaks,lat,lon)}m, mer={sea(lat,lon):.2f}km")
        print(f"{len(json.load(open(a.verifier)))-ko} témoins conformes sur {len(json.load(open(a.verifier)))}")
if __name__=="__main__": main()
