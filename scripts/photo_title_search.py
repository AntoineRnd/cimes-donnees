"""Conservative title-search variants for Commons discovery (never identity proof)."""
import re
import unicodedata

GENERIC=set("le la les de du des d l un une au aux parc jardin tour eglise chapelle fontaine lac pont mairie chateau belvedere monument musee site source grotte cascade mine mines fort porte fresque calvaire ville saint sainte st sur sous dans sans nom col sommet roche bois bassin lavoir arbre reserve espace naturel sensible".split())

def title_query(name):
    name=str(name or "")
    if "sans nom" in name.lower(): return None
    words=re.findall(r"[^\W_]+",name,flags=re.UNICODE)
    def norm(w):
        return unicodedata.normalize("NFKD",w.lower()).encode("ascii","ignore").decode()
    distinctive=[w for w in words if len(norm(w))>=3 and norm(w) not in GENERIC and not w.isdigit()]
    if not distinctive: return None
    # Match distinctive tokens independently: inserted words and missing prepositions
    # must not hide a valid file (e.g. Pont de la Tannerie ... Guiers Mort).
    return " ".join('intitle:"'+w+'"' for w in distinctive[:4])
