from atlas_iris import districts,assign
import h3
c=h3.latlng_to_cell(45.18,5.72,10)
lat,lon=h3.cell_to_latlng(c)
r=[[lon-.001,lat-.001],[lon+.001,lat-.001],[lon+.001,lat+.001],[lon-.001,lat+.001],[lon-.001,lat-.001]]
def f(code,typ):return {"properties":{"CODE_IRIS":code,"NOM_IRIS":"Test","TYP_IRIS":typ},"geometry":{"type":"Polygon","coordinates":[r]}}
rows=districts([f("381850101","H"),f("381850000","Z"),f("381850103","A"),f("381850104","D")])
assert list(rows)==["381850101"]
assert assign(rows,[c,c])["381850101"]==[c]
assert not assign(districts([f("381850101","H"),f("381850102","H")]),[c])
print("IRIS: unique centre, no double credit, no whole-commune duplicate")
