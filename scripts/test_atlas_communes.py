import h3
from atlas_communes import build
def f(code,name,coords):
    return {"properties":{"code":code,"nom":name},"geometry":{"type":"Polygon","coordinates":coords}}
outer=[[5.7,45.1],[5.8,45.1],[5.8,45.2],[5.7,45.2],[5.7,45.1]]
hole=[[5.73,45.13],[5.77,45.13],[5.77,45.17],[5.73,45.17],[5.73,45.13]]
tiles,names=build([f("38185","Test",[outer,hole]),f("97101","Outre-mer",[outer])])
assert names=={"38185":"Test"}
assert h3.latlng_to_cell(45.12,5.72,5) in tiles
assert len(next(iter(tiles.values()))["38185"]["polygons"][0])==2
print("Commune shards: INSEE identity, polygon holes, metropolitan scope")
