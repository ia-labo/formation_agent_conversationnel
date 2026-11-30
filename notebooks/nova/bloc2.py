"""À distribuer au début du bloc 2.

Contient la correction du bloc 1 (ingestion naïve, découpage fixe, RAG minimal)
et les outils fournis du bloc 2 (ingestion propre, métadonnées, découpage par
structure, tokenisation BM25, reclassement, prompt v1).
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

from nova.commun import (
    CORPUS,
    PROMPT_SYSTEME_V0,
    IndexVectoriel,
    Passage,
    Reponse,
    appeler_llm,
)


# --------------------------------------------------------------------------
# Correction du bloc 1 : ingestion naïve, découpage fixe, RAG minimal
# --------------------------------------------------------------------------
def charger_html_brut() -> list[Passage]:
    """Texte brut de chaque page HTML, menus et pieds de page compris."""
    from bs4 import BeautifulSoup

    pages = []
    for chemin in sorted((CORPUS / "html").rglob("*.html")):
        texte = BeautifulSoup(chemin.read_text(encoding="utf-8"), "html.parser").get_text(" ", strip=True)
        pages.append(Passage(texte, str(chemin.relative_to(CORPUS))))
    return pages


def charger_pdf_brut() -> list[Passage]:
    """Texte brut de chaque PDF, page après page."""
    from pypdf import PdfReader

    documents = []
    for chemin in sorted((CORPUS / "pdf").glob("*.pdf")):
        texte = "\n".join(page.extract_text() or "" for page in PdfReader(chemin).pages)
        documents.append(Passage(texte, str(chemin.relative_to(CORPUS))))
    return documents


def decouper(texte: str, taille: int = 1000, chevauchement: int = 100) -> list[str]:
    """Découpage à taille fixe avec chevauchement."""
    pas = taille - chevauchement
    return [texte[i:i + taille] for i in range(0, max(len(texte) - chevauchement, 1), pas)]


def passages_bloc1() -> list[Passage]:
    """Tous les documents découpés naïvement, comme au bloc 1."""
    return [
        Passage(morceau, doc.source, {"source": doc.source})
        for doc in charger_html_brut() + charger_pdf_brut()
        for morceau in decouper(doc.texte)
    ]


def formater_passages(passages: list[Passage]) -> str:
    """Bloc de contexte numéroté, avec la source de chaque extrait."""
    return "\n\n".join(f"[{p.source}]\n{p.texte}" for p in passages)


def construire_prompt(question: str, passages: list[Passage], systeme: str = PROMPT_SYSTEME_V0) -> list[dict]:
    contexte = formater_passages(passages)
    return [
        {"role": "system", "content": systeme},
        {"role": "user", "content": f"Extraits :\n{contexte}\n\nQuestion : {question}"},
    ]


def rag_simple(question: str, index: IndexVectoriel, k: int = 4) -> Reponse:
    """Le RAG minimal du bloc 1."""
    passages = index.rechercher(question, k)
    return Reponse(appeler_llm(construire_prompt(question, passages)).content or "", passages)


# --------------------------------------------------------------------------
# Outils du bloc 2 : ingestion propre, métadonnées, découpage par structure
# --------------------------------------------------------------------------
PAGES_SANS_VALEUR = {"mentions-legales.html", "cookies.html"}

# Statut des documents : c'est cette information qui permet d'écarter
# l'archive 2025 et de faire primer la délibération sur la page web.
METADONNEES_PDF = {
    "reglement_intervention_2026.pdf": {"titre": "Règlement d'intervention 2026", "date": "2026-01-01", "statut": "en_vigueur"},
    "deliberation_CA_2026-014.pdf": {"titre": "Délibération 2026-014 modifiant le règlement 2026", "date": "2026-04-01", "statut": "en_vigueur"},
    "guide_label_qualite_nova.pdf": {"titre": "Guide du label Qualité Nova", "date": "2026-01-01", "statut": "en_vigueur"},
    "rapport_activite_2025.pdf": {"titre": "Rapport d'activité 2025", "date": "2026-03-01", "statut": "en_vigueur"},
    "reglement_intervention_2025.pdf": {"titre": "Règlement d'intervention 2025 (archive)", "date": "2025-01-01", "statut": "archive"},
}

MOIS = {m: i for i, m in enumerate(
    ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
     "août", "septembre", "octobre", "novembre", "décembre"], start=1)}


def date_iso(texte: str) -> str:
    """'15 janvier 2026' ou '15/01/2026' -> '2026-01-15' ; chaîne vide si rien trouvé."""
    if m := re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", texte):
        return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"
    if m := re.search(r"(\d{1,2})(?:er)? (\w+) (\d{4})", texte):
        if m[2].lower() in MOIS:
            return f"{m[3]}-{MOIS[m[2].lower()]:02d}-{int(m[1]):02d}"
    return ""


def tableau_en_texte(lignes: list[list[str | None]]) -> str:
    """Tableau -> lignes 'colonne : valeur' lisibles par un LLM."""
    entete = [c or "" for c in lignes[0]]
    rendu = [" | ".join(entete)]
    rendu += [" | ".join(f"{h} : {c or ''}" for h, c in zip(entete, ligne, strict=False)) for ligne in lignes[1:]]
    return "\n".join(rendu)


def sections_html(chemin: Path) -> list[Passage]:
    """Une page HTML nettoyée, découpée par titre h2, titre de page recopié."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(chemin.read_text(encoding="utf-8"), "html.parser")
    main = soup.find("main")
    maj = main.find(class_="maj")
    meta = {"date": date_iso(maj.get_text()) if maj else "", "statut": "en_vigueur", "type": "html"}
    for table in main.find_all("table"):
        lignes = [[c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])] for tr in table.find_all("tr")]
        table.replace_with(soup.new_string("\n" + tableau_en_texte(lignes) + "\n"))
    titre = main.find("h1").get_text(strip=True)
    source = str(chemin.relative_to(CORPUS))
    morceaux = [m.strip() for m in re.split(r"\n(?=## )", _texte_avec_titres(main))]
    # Le premier morceau peut ne contenir que le titre h1 : rien à indexer
    return [Passage(f"{titre}\n{m}", source, dict(meta)) for m in morceaux if m and m != titre]


def _texte_avec_titres(main: Any) -> str:
    for h2 in main.find_all("h2"):
        h2.insert_before("\n## ")
    for el in main.find_all(["h1", "p", "li", "h2"]):
        el.insert_after("\n")
    return re.sub(r"\n{2,}", "\n", main.get_text(" ")).replace("\n ", "\n")


def charger_html_propre() -> list[Passage]:
    return [
        passage
        for chemin in sorted((CORPUS / "html").rglob("*.html"))
        if chemin.name not in PAGES_SANS_VALEUR
        for passage in sections_html(chemin)
    ]


def pages_pdf(chemin: Path) -> tuple[str, list[str]]:
    """Texte hors tableaux + tableaux rendus en texte, via pdfplumber."""
    import pdfplumber

    textes, tableaux = [], []
    with pdfplumber.open(chemin) as pdf:
        for page in pdf.pages:
            reste = page
            for table in page.find_tables():
                tableaux.append(tableau_en_texte(table.extract()))
                reste = reste.outside_bbox(table.bbox)
            textes.append(reste.extract_text() or "")
    # Pieds de page répétés ("... Page 3") : du bruit pour la recherche
    texte = re.sub(r"(?m)^.* Page \d+$\n?", "", "\n".join(textes))
    return texte, tableaux


RE_ARTICLE = re.compile(r"\n(?=Article \d+\b)")


def sections_pdf(chemin: Path) -> list[Passage]:
    """Un passage par article, un passage par tableau."""
    texte, tableaux = pages_pdf(chemin)
    meta = {**METADONNEES_PDF[chemin.name], "type": "pdf"}
    source = str(chemin.relative_to(CORPUS))
    titre = meta.pop("titre")
    articles = [a.strip() for a in RE_ARTICLE.split(texte) if a.strip()]
    passages = [Passage(f"{titre}\n{a}", source, dict(meta)) for a in articles]
    passages += [Passage(f"{titre}\nTableau :\n{t}", source, dict(meta)) for t in tableaux]
    return passages


def charger_pdf_structure() -> list[Passage]:
    return [p for chemin in sorted((CORPUS / "pdf").glob("*.pdf")) for p in sections_pdf(chemin)]


# --------------------------------------------------------------------------
# Outils du bloc 2 : tokenisation BM25, reclassement, consigne de génération
# --------------------------------------------------------------------------
def tokens(texte: str) -> list[str]:
    """Tokenisation BM25 : minuscules, sans accents, nombres collés ('7 500' -> '7500')."""
    texte = unicodedata.normalize("NFKD", texte.lower()).encode("ascii", "ignore").decode()
    texte = re.sub(r"(?<=\d)[   ](?=\d{3}\b)", "", texte)
    return re.findall(r"\w+", texte)


MODELE_RECLASSEMENT = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
_reclasseur = None


def reclasser(question: str, passages: list[Passage], garder: int) -> list[Passage]:
    """Reclassement par cross-encoder multilingue (modèle téléchargé au premier appel)."""
    global _reclasseur
    from sentence_transformers import CrossEncoder

    _reclasseur = _reclasseur or CrossEncoder(MODELE_RECLASSEMENT)
    classement = _reclasseur.rank(question, [p.texte for p in passages], top_k=garder)
    return [passages[r["corpus_id"]] for r in classement]


PROMPT_SYSTEME_V1 = PROMPT_SYSTEME_V0 + """
- Chaque extrait indique sa source, sa date et son statut. Si deux extraits se contredisent,
  applique le texte le plus récent (une délibération modifie le règlement à partir de sa date d'effet)
  et signale la date d'effet. N'utilise jamais un document au statut « archive » pour décrire les règles actuelles.
- Si la question est ambiguë (tranche de revenus, surface, type de travaux inconnus), demande la précision
  manquante au lieu de supposer."""


def formater_passages_v1(passages: list[Passage]) -> str:
    return "\n\n".join(
        f"[{p.source} | date : {p.meta.get('date') or 'inconnue'} | statut : {p.meta.get('statut', '?')}]\n{p.texte}"
        for p in passages
    )
