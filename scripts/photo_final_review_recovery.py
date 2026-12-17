"""Reconstruct failed audit sheets exclusively from previously downloaded artifacts."""
import csv,json,pathlib
from PIL import Image
from photo_final_review import sheet,write
def main():
 root=pathlib.Path("recovered")
 seen=[]
 for i in range(3):
  part=root/str(i)
  p=next(part.glob("*grille-controle.csv"))
  with p.open(encoding="utf-8-sig",newline="") as f:rows=list(csv.DictReader(f,delimiter=";"))
  assert len(rows)==50
  for r in rows:
   r["numero"]=int(r["numero"])
   assert r["vignette"] and not r["erreur_vignette"]
   with Image.open(part/r["vignette"]) as im:im.verify()
   seen.append(r["numero"])
  sheet(rows,part/f"lacs-planche-{i+1:02d}.jpg",f"CIMES — lacs classiques {rows[0]['numero']} à {rows[-1]['numero']} • contrôle individuel")
  write(part/"bilan.json",{"expected":50,"rendered":50,"no_new_search":True,"reconstructed_from_saved_vignettes":True})
 assert seen==list(range(1,151))
 print("RECOVERY_OK 150/150; no Commons requests")
if __name__=="__main__":main()
