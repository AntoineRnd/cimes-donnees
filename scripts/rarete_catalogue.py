#!/usr/bin/env python3
"""Atlas V2: reconstruction locale du catalogue nommé et validation du ZIP corrigé.
N'écrit que le dossier de sortie demandé, jamais les lieux sources.
"""
import argparse, collections, hashlib, json, pathlib, subprocess, sys, tempfile
EXPECTED = "a791d77f1e0999fad00aa5ffd632ef030ca6880b457f1b5940d42c38fbf1702a"
COUNTS = {"classique": 140220, "remarquable": 36348, "exceptionnelle": 5173}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--catalogue", required=True, type=pathlib.Path)
    p.add_argument("--sortie", required=True, type=pathlib.Path)
    a=p.parse_args()
    paths=sorted(f for f in a.catalogue.glob("*/lieux/*.json") if f.name != "index.json")
    regions={f.parent.parent.name for f in paths}
    assert len(regions)==22, f"22 régions attendues, trouvé {len(regions)}"
    all_ids=set(); named=[]; unnamed=0; duplicates=0
    for f in paths:
        for e in json.loads(f.read_text(encoding="utf-8"))["elements"]:
            ident=e["id"]
            if ident in all_ids:
                duplicates+=1
                continue
            all_ids.add(ident)
            if e.get("unnamed") or not (e.get("n") or "").strip():
                unnamed+=1
                continue
            named.append({**e, "reg": f.parent.parent.name})
    print(f"{len(all_ids)} lieux : {len(named)} nommés, {unnamed} sans nom ; {duplicates} répétitions inter-tuiles ignorées", flush=True)
    assert (len(all_ids),len(named),unnamed)==(185299,181741,3558), "Le catalogue source ne correspond pas au ZIP audité."
    script=pathlib.Path(__file__).with_name("rarete_finale.py").resolve()
    with tempfile.TemporaryDirectory() as tmp:
        tmp=pathlib.Path(tmp)
        (tmp/"catalogue-national.json").write_text(json.dumps(named,ensure_ascii=False),encoding="utf-8")
        subprocess.run([sys.executable,str(script),"corrige"],cwd=tmp,check=True)
        mapping_path=tmp/"rarete-par-lieu-corrigee.json"
        report_path=tmp/"rarete-nationale-corrigee.json"
        mapping=json.loads(mapping_path.read_text(encoding="utf-8"))
        assert set(mapping)=={e["id"] for e in named}, "Couverture des identifiants incorrecte"
        assert collections.Counter(mapping.values())==COUNTS, "Répartition inattendue"
        digest=hashlib.sha256(json.dumps(mapping,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
        print("SHA256 canonique :",digest,flush=True)
        assert digest==EXPECTED, "Différence avec les affectations du ZIP corrigé : aucun résultat n'est publié."
        a.sortie.mkdir(parents=True,exist_ok=True)
        for f in (mapping_path,report_path):
            (a.sortie/f.name).write_bytes(f.read_bytes())
        print("Validation exacte des 181741 affectations : OK")
if __name__=="__main__":
    main()
