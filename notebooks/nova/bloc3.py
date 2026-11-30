"""À distribuer au début du bloc 3.

Contient la correction du bloc 2 (fusion RRF, recherche hybride, RAG amélioré,
prompt du juge) et les outils fournis du bloc 3 (définitions métier, exemples,
prompt SQL). La correction du Text-to-SQL est dans nova/correction_sql.py.
"""

from __future__ import annotations

from typing import Any

from nova import commun
from nova.bloc2 import (
    PROMPT_SYSTEME_V1,
    charger_html_propre,
    charger_pdf_structure,
    formater_passages_v1,
    reclasser,
    tokens,
)
from nova.commun import Passage, Reponse, appeler_llm, ouvrir_index


# --------------------------------------------------------------------------
# Correction du bloc 2 : recherche hybride
# --------------------------------------------------------------------------
def fusion_rrf(classements: list[list[int]], k: int = 60) -> list[int]:
    """Reciprocal Rank Fusion : additionne 1/(k + rang) pour chaque liste."""
    scores: dict[int, float] = {}
    for classement in classements:
        for rang, ident in enumerate(classement):
            scores[ident] = scores.get(ident, 0.0) + 1 / (k + rang + 1)
    return sorted(scores, key=scores.get, reverse=True)


class RechercheHybride:
    """Vecteurs + BM25 fusionnés, filtre sur le statut, reclassement facultatif."""

    def __init__(self, passages: list[Passage], nom_index: str = "nova_bloc2") -> None:
        from rank_bm25 import BM25Okapi

        self.passages = passages
        self.index = ouvrir_index(nom_index, lambda: passages)
        self.bm25 = BM25Okapi([tokens(p.texte) for p in passages])
        self.position = {(p.source, p.texte): i for i, p in enumerate(passages)}

    def _vecteurs(self, question: str, n: int, filtre: dict | None) -> list[int]:
        trouves = self.index.rechercher(question, n, filtre)
        return [self.position[(p.source, p.texte)] for p in trouves]

    def _bm25(self, question: str, n: int, exclure_archives: bool) -> list[int]:
        scores = self.bm25.get_scores(tokens(question))
        ordre = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        gardes = [i for i in ordre if not (exclure_archives and self.passages[i].meta.get("statut") == "archive")]
        return gardes[:n]

    def rechercher(self, question: str, k: int = 5, candidats: int = 20,
                   reclassement: bool = False, exclure_archives: bool = True) -> list[Passage]:
        filtre = {"statut": {"$ne": "archive"}} if exclure_archives else None
        fusion = fusion_rrf([self._vecteurs(question, candidats, filtre),
                             self._bm25(question, candidats, exclure_archives)])
        trouves = [self.passages[i] for i in fusion[:candidats]]
        return reclasser(question, trouves, k) if reclassement else trouves[:k]


def rag_ameliore(question: str, recherche: RechercheHybride, **options: Any) -> Reponse:
    """Le RAG du bloc 2 avec les leviers activés par défaut."""
    passages = recherche.rechercher(question, **options)
    messages = [
        {"role": "system", "content": PROMPT_SYSTEME_V1},
        {"role": "user", "content": f"Extraits :\n{formater_passages_v1(passages)}\n\nQuestion : {question}"},
    ]
    return Reponse(appeler_llm(messages).content or "", passages)


def recherche_bloc2() -> RechercheHybride:
    """Recherche hybride sur le corpus nettoyé (index construit une fois, puis réutilisé)."""
    return RechercheHybride(charger_html_propre() + charger_pdf_structure())


# --------------------------------------------------------------------------
# Correction du bloc 2 : le juge
# --------------------------------------------------------------------------
PROMPT_JUGE = """Tu évalues la réponse d'un assistant de Nova Rénov.
Question : {question}
Réponse attendue : {attendue}
Comportement attendu : {comportement} (repondre, demander_precision ou refuser)
Réponse de l'assistant : {reponse}

Note sur 2 :
- 2 : correcte et complète sur les éléments essentiels de la réponse attendue, comportement attendu respecté.
- 1 : partiellement correcte (élément essentiel manquant), ou correcte avec une erreur en plus.
- 0 : fausse, inventée, ou mauvais comportement (répond alors qu'il fallait refuser ou demander une précision, refuse alors qu'il fallait répondre).
Ne pénalise pas la formulation ni les informations exactes en plus. Sois strict sur les chiffres.
Réponds uniquement en JSON : {{"note": 0, "justification": "une phrase"}}"""


def juger(question: dict, reponse: str, prompt: str = PROMPT_JUGE) -> dict:
    """Le juge de nova.commun, avec le prompt de référence par défaut (utilisé par l'agent du bloc 4)."""
    return commun.juger(question, reponse, prompt)


# --------------------------------------------------------------------------
# Outils du bloc 3 : définitions métier, exemples, prompt SQL
# --------------------------------------------------------------------------
DEFINITIONS_METIER = """Définitions métier (à appliquer systématiquement) :
- Un dossier « accordé » a le statut 'accorde' ou 'paye'. Les dossiers 'abandonne' ont un montant_accorde
  renseigné mais ne doivent JAMAIS être comptés comme accordés.
- Un dossier « en cours d'instruction » a le statut 'depose' ou 'en_instruction'.
- « Dossiers déposés en AAAA » = tous les dossiers dont date_depot est dans l'année, quel que soit leur statut.
- Pour un taux ou une part, multiplie par 100.0 (sinon SQLite fait une division entière) et renvoie
  une ligne par année ou par catégorie plutôt qu'un booléen de comparaison.
- Taux de refus = refusés / dossiers décidés (statut 'refuse', 'accorde', 'paye' ou 'abandonne').
  Le dénominateur n'est jamais COUNT(*) : les dossiers 'depose' et 'en_instruction' ne sont pas décidés.
- Délai d'instruction = julianday(date_decision) - julianday(date_depot), en jours.
- L'année d'un dossier est celle de date_depot : strftime('%Y', date_depot). Les dates sont du texte ISO.
- Valeurs de tranche : 'Azur', 'Sauge', 'Ambre', 'Ivoire'. Codes d'aide : 'PNI', 'PNC', 'BSP', 'PNZ'.
- Les noms de département sont dans departements.nom (jointure sur departements.code)."""

EXEMPLES_SQL = """Exemples :
Q : Combien de dossiers PNI ont été payés en 2025 ?
SQL : SELECT COUNT(*) FROM dossiers WHERE aide_code = 'PNI' AND statut = 'paye' AND strftime('%Y', date_depot) = '2025';
Q : Quel est le montant total accordé en Prime Nova Isolation pour les dossiers déposés en 2025 ?
SQL : SELECT SUM(montant_accorde) FROM dossiers
      WHERE aide_code = 'PNI' AND statut IN ('accorde', 'paye') AND strftime('%Y', date_depot) = '2025';
Q : Quelle est la part de dossiers abandonnés chaque année ?
SQL : SELECT strftime('%Y', date_depot) AS annee, ROUND(100.0 * SUM(statut = 'abandonne') / COUNT(*), 1) AS part
      FROM dossiers GROUP BY annee;
Q : Combien d'artisans sont labellisés dans le département Bas-Orbe ?
SQL : SELECT COUNT(*) FROM artisans a JOIN departements d ON d.code = a.departement_code
      WHERE d.nom = 'Bas-Orbe' AND a.numero_label IS NOT NULL;"""

PROMPT_SQL = """Tu traduis des questions en une requête SQLite unique, en lecture seule (SELECT).
Schéma :
{schema}

{definitions}

{exemples}

Règles : une seule requête SELECT, uniquement les tables du schéma, jamais de colonnes
personnelles (nom, adresse, revenus) d'un demandeur. Si la question demande des données personnelles
ou ne peut pas être traitée avec ce schéma, réponds exactement REFUS.
Réponds uniquement avec la requête, sans explication, dans un bloc ```sql."""
