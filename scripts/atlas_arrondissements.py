"""Municipal arrondissements only. IGN WFS, public data, no player information."""
import json, pathlib, requests, xml.etree.ElementTree as ET, collections
from atlas_communes import build
BASE="https://data.geopf.fr/wfs/ows"
def get(**kw):
    r=requests.get(BASE,params={"service":"WFS","version":"2.0.0",**kw},timeout=120)
    r.raise_for_status()
    return r
root=ET.fromstring(get(request="GetCapabilities").content)
layers=[n.text for n in root.findall(".//{*}FeatureType/{*}Name")]
candidates=[x for x in layers if x and x.lower().endswith(":arrondissement_municipal")]
print("Municipal layers:",candidates,flush=True)
expected={**{str(75100+n):("Paris",n) for n in range(1,21)},**{str(69380+n):("Lyon",n) for n in range(1,10)},**{str(13200+n):("Marseille",n) for n in range(1,17)}}
def normalize(features):
    out=[]
    for f in features:
        p={k.lower():v for k,v in f["properties"].items()}
        code=str(p.get("insee_arm") or p.get("code_insee") or p.get("code") or "")
        if code not in expected:continue
        city,n=expected[code]
        out.append({"type":"Feature","properties":{"code":code,"nom":f"{city} · {n}{'er' if n==1 else 'e'} arrondissement"},"geometry":f["geometry"]})
    assert len(out)==45 and {f["properties"]["code"] for f in out}==set(expected),"unexpected arrondissement coverage"
    return out
# Prefer the official ADMIN EXPRESS COG CARTO layer, then other IGN administrative layers.
candidates=sorted(candidates,key=lambda x:(0 if "adminexpress" in x.lower() and "cog" in x.lower() and "carto" in x.lower() else 1 if "adminexpress" in x.lower() else 2,x))
features=None;source=None
for layer in candidates:
    try:
        d=get(request="GetFeature",typeNames=layer,outputFormat="application/json",srsName="EPSG:4326",count=100).json()
        features=normalize(d["features"]);source=layer;break
    except Exception as exc:print(layer,str(exc),flush=True)
assert features is not None,"No verified official municipal arrondissement layer"
tiles,names=build(features)
assert set(names)==set(expected)
out=pathlib.Path("enrichi/atlas-arrondissements");out.mkdir(parents=True,exist_ok=True)
for tile,records in sorted(tiles.items()):
    (out/(tile+".json")).write_text(json.dumps({"schema":1,"communes":records},ensure_ascii=False,separators=(",",":")),encoding="utf-8")
(out/"index.json").write_text(json.dumps({"schema":1,"tileRes":5,"count":45,"tiles":sorted(tiles),"source":"IGN WFS "+source,"replaces":["75056","69123","13055"],"cities":dict(collections.Counter(city for city,_ in expected.values()))},ensure_ascii=False))
print("45 arrondissements:",len(tiles),"tiles;",source,flush=True)
