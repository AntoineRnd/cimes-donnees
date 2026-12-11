#!/usr/bin/env python3
"""Tests sur données synthétiques (aucun téléchargement) : règles, lecture des fichiers, chaîne complète."""
import json,os,subprocess,sys,tempfile,zipfile,io
sys.path.insert(0,os.path.dirname(__file__))
import ambiances as A
import shapefile,h3
ok=0
def eq(a,b,msg):
    global ok
    assert a==b,f"{msg} : obtenu {a!r}, attendu {b!r}";ok+=1
# 1. règles
D={"75056":(1,2100000),"69123":(1,520000),"38185":(1,158000),"29232":(2,63000),"46240":(5,600),"41034":(6,900),"28422":(4,3000),"99999":(2,12000),"74119":(3,9000)}
M={"74056":"T","38185":"P","74119":"P"}
eq(A.classify(44.66,-1.21,"33009",D,M,0.4,0),"littoral","plage atlantique")
eq(A.classify(43.28,5.33,"13055",D,M,1.0,0),"mediterranee","côte méditerranéenne")
eq(A.classify(41.39,9.16,"2A041",D,M,0.2,0),"mediterranee","Corse")
eq(A.classify(45.92,6.87,"74056",D,M,40,4800),"montagne","commune classée totalement")
eq(A.classify(45.03,5.14,"74056",D,M,90,0),"campagne","commune classée sans relief proche : cas Bésayes")
eq(A.classify(45.20,5.73,"38185",D,M,200,1300),"montagne","partiellement classée + sommet 1 300 m")
eq(A.classify(46.40,6.59,"74119",D,M,300,0),"village","partiellement classée sans sommet proche : pas montagne (bord de lac)")
eq(A.classify(45.0,5.1,"26999",D,M,150,1250),"montagne","non classée mais sommet de 1 200 m ou plus à moins de 6 km")
eq(A.classify(45.76,4.82,"69123",D,M,250,0),"grande-ville","Lyon : port fluvial, pas littoral")
eq(A.classify(48.0,-4.10,"29232",D,M,12,0),"grande-ville","centre intermédiaire de 63 000 habitants")
eq(A.classify(47.0,3.0,"99999",D,M,200,0),"village","centre intermédiaire de 12 000 habitants")
eq(A.classify(44.80,1.62,"46240",D,M,200,0),"village","Rocamadour : la densité INSEE ne voit pas la foule touristique")
eq(A.classify(47.62,1.52,"41034",D,M,300,0),"campagne","Chambord")
eq(A.classify(47.0,1.0,"00000",D,M,None,0),"campagne","commune inconnue")
eq(A.classify(43.21,2.36,"11069",D,M,45,0),"campagne","Carcassonne hors grille : campagne, pas méditerranée")
eq(A.is_med(43.70,7.26),True,"Nice");eq(A.is_med(43.48,-1.56),False,"Biarritz");eq(A.is_med(48.6,-1.5),False,"Mont-Saint-Michel")
eq(A.is_med(42.52,3.10),True,"Collioure");eq(A.is_med(46.40,6.59),False,"Léman (pas de mer de toute façon)")
# Commune qui contient le centre prioritaire sur une commune voisine.
z=h3.latlng_to_cell(48.86,2.35,7)
lat,lon=h3.cell_to_latlng(z)
a1,b1=h3.cell_to_boundary(z)[0]
def ring(a,b,d):
    return [(a-d,b-d),(a-d,b+d),(a+d,b+d),(a+d,b-d),(a-d,b-d)]
sliver=ring((lat+a1)/2,(lon+b1)/2,0.00004)
center=ring(lat,lon,0.00004)
eq(A.assign_communes([("00001",sliver,[],"voisine"),("00002",center,[],"centrale")])[z],"00002","commune au centre prioritaire")
# 2. chaîne complète sur un petit territoire inventé
T=tempfile.mkdtemp()
def sq(code,lat,lon,d=0.06):
    return {"type":"Feature","properties":{"code":code,"nom":code},"geometry":{"type":"Polygon","coordinates":[[[lon-d,lat-d],[lon+d,lat-d],[lon+d,lat+d],[lon-d,lat+d],[lon-d,lat-d]]]}}
C=[sq("33009",44.66,-1.10),sq("13055",43.35,5.37),sq("74056",45.92,6.87),sq("75056",48.86,2.35),sq("28422",48.27,1.63),sq("41034",47.62,1.52),sq("74119",46.38,6.59)]
json.dump({"type":"FeatureCollection","features":C},open(f"{T}/communes.geojson","w"))
open(f"{T}/densite.csv","w").write("code_insee;nom;grille_densite;grille_densite_texte;population\n75056;Paris;1;Grands centres urbains;2100000\n28422;Voves;4;Petites villes;3000\n41034;Chambord;6;Rural à habitat dispersé;90\n33009;Arcachon;2;Centres urbains intermédiaires;11000\n13055;Marseille;1;Grands centres urbains;870000\n74119;Évian;3;Ceintures urbaines;9000\n")
open(f"{T}/montagne.csv","w").write("Code commune;Nom;Classement\n74056;Chamonix;totalement\n74119;Évian;partiellement\n")
# mer : un rectangle d'Atlantique à l'ouest de -1.15 et une Méditerranée au sud de 43.31 ; le « lac » n'y est pas
buf={k:io.BytesIO() for k in ("shp","shx","dbf")}
w=shapefile.Writer(shp=buf["shp"],shx=buf["shx"],dbf=buf["dbf"],shapeType=shapefile.POLYGON);w.field("FID","N")
w.poly([[[-3,44],[-1.15,44],[-1.15,46],[-3,46],[-3,44]]]);w.record(1)
w.poly([[[4,42],[7,42],[7,43.31],[4,43.31],[4,42]]]);w.record(2);w.close()
with zipfile.ZipFile(f"{T}/mer.zip","w") as z:
    for k,b in buf.items(): z.writestr(f"water_polygons.{k}",b.getvalue())
os.makedirs(f"{T}/cat/rhone-alpes/lieux")
json.dump({"elements":[{"id":"n1","c":"sommet","lat":45.88,"lon":6.89,"ele":3842,"n":"Aiguille"},{"id":"n2","c":"sommet","lat":46.33,"lon":6.62,"ele":700,"n":"Colline"},{"id":"n3","c":"site","lat":44.66,"lon":-1.23,"n":"Îlot"}]},open(f"{T}/cat/rhone-alpes/lieux/x.json","w"))
W=[{"lieu":"îlot hors contour simplifié","lat":44.66,"lon":-1.23,"attendu":["littoral"]},
   {"lieu":"plage (à 1 km de la mer)","lat":44.66,"lon":-1.14,"attendu":["littoral"]},
   {"lieu":"arrière-pays (à 8 km de la mer)","lat":44.66,"lon":-1.05,"attendu":["campagne","village"]},
   {"lieu":"Marseille, bord de mer","lat":43.32,"lon":5.37,"attendu":["mediterranee"]},
   {"lieu":"Marseille, quartiers nord à 7 km","lat":43.38,"lon":5.37,"attendu":["grande-ville"]},
   {"lieu":"Chamonix","lat":45.92,"lon":6.87,"attendu":["montagne"]},
   {"lieu":"Paris","lat":48.86,"lon":2.35,"attendu":["grande-ville"]},
   {"lieu":"Voves","lat":48.27,"lon":1.63,"attendu":["village"]},
   {"lieu":"Chambord","lat":47.62,"lon":1.52,"attendu":["campagne"]},
   {"lieu":"Évian (lac, commune partiellement classée, pas de sommet de 800 m)","lat":46.38,"lon":6.59,"attendu":["village"]}]
json.dump(W,open(f"{T}/temoins.json","w"),ensure_ascii=False)
r=subprocess.run([sys.executable,os.path.join(os.path.dirname(__file__),"ambiances.py"),"--communes",f"{T}/communes.geojson","--densite",f"{T}/densite.csv",
  "--montagne",f"{T}/montagne.csv","--mer",f"{T}/mer.zip","--catalogue",f"{T}/cat","--sortie",f"{T}/out","--verifier",f"{T}/temoins.json"],capture_output=True,text=True)
print(r.stdout.strip())
assert r.returncode==0,r.stderr
eq(r.stdout.count("ÉCART"),0,"témoins synthétiques")
idx=json.load(open(f"{T}/out/index.json"))
eq(set(idx["repartition"])<=set(A.CODES),True,"codes connus")
tuiles=[f for f in os.listdir(f"{T}/out") if f!="index.json"]
eq(all(h3.get_resolution(f[:-5])==5 for f in tuiles),True,"fichiers nommés par tuile H3 res 5, comme les lieux")
cell=json.load(open(f"{T}/out/"+tuiles[0]))
eq(cell["res"],7,"résolution des zones");eq(all(h3.get_resolution(c)==7 for c in cell["cells"]),True,"cellules res 7")
print(f"{ok} vérifications réussies")

from shapely.geometry import box
from shapely.strtree import STRtree
estuary=[box(-.1,-.0005,.1,.0005)]
coast=[box(-.1,-.1,0,.1)]
assert A.sea_share(0,0,estuary,STRtree(estuary))<.10
assert A.sea_share(0,.017,coast,STRtree(coast))>=.10
assert A.sea_share(0,.04,coast,STRtree(coast))==0
print("Mer ouverte: estuaire exclu, côte conservée")
