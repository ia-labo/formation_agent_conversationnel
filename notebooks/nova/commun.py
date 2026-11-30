"""Briques communes, distribuées dès le début : configuration, appels au LLM,
jeu de test, index vectoriel, base SQLite en lecture seule, notes d'évaluation.

Ce fichier ne contient aucune correction d'atelier.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
logger = logging.getLogger("nova")

# --------------------------------------------------------------------------
# Configuration : tout passe par un client compatible OpenAI, ce qui permet de
# changer de fournisseur (Mistral, Albert, OpenAI, vLLM, Ollama...) sans
# toucher au code, en modifiant seulement le fichier .env.
# --------------------------------------------------------------------------
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.mistral.ai/v1")
LLM_MODEL = os.environ.get("LLM_MODEL", "mistral-small-latest")
JUGE_MODEL = os.environ.get("JUGE_MODEL", "mistral-medium-latest")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "mistral-embed")
TIMEOUT_S = 60.0
MAX_RETRIES = 3  # le client rejoue lui-même les 429, 5xx et timeouts

CONSOMMATION = {"appels": 0, "tokens_entree": 0, "tokens_sortie": 0}


def trouver_corpus() -> Path:
    """Localise le dossier du corpus (variable NOVA_CORPUS, sinon dossiers parents)."""
    if os.environ.get("NOVA_CORPUS"):
        return Path(os.environ["NOVA_CORPUS"])
    for parent in [Path.cwd(), *Path.cwd().parents]:
        for nom in ("corpus", "corpus_nova_renov"):
            if (parent / nom / "db" / "nova_renov.db").exists():
                return parent / nom
    raise FileNotFoundError(
        "Corpus introuvable : lancer le notebook depuis le dossier de la formation "
        "ou définir NOVA_CORPUS dans le fichier .env"
    )


CORPUS = trouver_corpus()
DB_PATH = CORPUS / "db" / "nova_renov.db"
# Dossier notebooks/, comme avant le découpage en paquet : l'index du bloc 1 y est aussi créé
INDEX_DIR = Path(__file__).parent.parent / "index_chroma"

_client: OpenAI | None = None


def client() -> OpenAI:
    """Client LLM partagé, créé au premier appel."""
    global _client
    if _client is not None:
        return _client
    cle = os.environ.get("LLM_API_KEY")
    if not cle:
        raise RuntimeError("LLM_API_KEY absente : copier .env.example en .env et la renseigner.")
    _client = OpenAI(base_url=LLM_BASE_URL, api_key=cle, timeout=TIMEOUT_S, max_retries=MAX_RETRIES)
    return _client


def _journaliser(modele: str, usage: Any, debut: float) -> None:
    entree = getattr(usage, "prompt_tokens", 0) or 0
    sortie = getattr(usage, "completion_tokens", 0) or 0
    CONSOMMATION["appels"] += 1
    CONSOMMATION["tokens_entree"] += entree
    CONSOMMATION["tokens_sortie"] += sortie
    logger.info("modele=%s tokens_entree=%s tokens_sortie=%s duree=%.1fs",
                modele, entree, sortie, time.perf_counter() - debut)


def appeler_llm(messages: list[dict], tools: list[dict] | None = None,
                model: str | None = None, temperature: float = 0.0) -> Any:
    """Un appel de chat ; renvoie le message de l'assistant (texte ou appels d'outils)."""
    modele = model or LLM_MODEL
    options = {"tools": tools} if tools else {}
    debut = time.perf_counter()
    reponse = client().chat.completions.create(
        model=modele, messages=messages, temperature=temperature, **options
    )
    _journaliser(modele, reponse.usage, debut)
    return reponse.choices[0].message


def demander(question: str, systeme: str, **options: Any) -> str:
    """Raccourci : une question, un prompt système, une réponse texte."""
    messages = [{"role": "system", "content": systeme}, {"role": "user", "content": question}]
    return appeler_llm(messages, **options).content or ""


def vectoriser(textes: list[str], lot: int = 32) -> list[list[float]]:
    """Embeddings par lots, pour rester sous la limite de taille des requêtes."""
    vecteurs: list[list[float]] = []
    for i in range(0, len(textes), lot):
        debut = time.perf_counter()
        reponse = client().embeddings.create(model=EMBED_MODEL, input=textes[i:i + lot])
        _journaliser(EMBED_MODEL, reponse.usage, debut)
        vecteurs += [d.embedding for d in reponse.data]
    return vecteurs


# --------------------------------------------------------------------------
# Jeu de test
# --------------------------------------------------------------------------
def charger_questions(ids: list[str] | None = None) -> list[dict]:
    """Questions du jeu de test, éventuellement filtrées par identifiant."""
    questions = json.loads((CORPUS / "tests" / "jeu_de_test.json").read_text(encoding="utf-8"))
    if ids is None:
        return questions
    return [q for q in questions if q["id"] in ids]


def plage(debut: int, fin: int) -> list[str]:
    """plage(1, 28) -> ['Q01', ..., 'Q28']"""
    return [f"Q{i:02d}" for i in range(debut, fin + 1)]


# --------------------------------------------------------------------------
# Passages, réponses et index vectoriel
# --------------------------------------------------------------------------
@dataclass
class Passage:
    texte: str
    source: str
    meta: dict = field(default_factory=dict)


@dataclass
class Reponse:
    texte: str
    passages: list[Passage] = field(default_factory=list)

    @property
    def sources(self) -> list[str]:
        return sorted({p.source for p in self.passages})


class IndexVectoriel:
    """Collection Chroma persistante, alimentée avec nos propres embeddings."""

    def __init__(self, nom: str) -> None:
        import chromadb

        self.base = chromadb.PersistentClient(path=str(INDEX_DIR))
        self.nom = nom
        self.collection = self.base.get_or_create_collection(nom)

    def remplir(self, passages: list[Passage]) -> None:
        """Vide la collection puis indexe les passages."""
        self.base.delete_collection(self.nom)
        self.collection = self.base.get_or_create_collection(self.nom)
        self.collection.add(
            ids=[f"p{i}" for i in range(len(passages))],
            embeddings=vectoriser([p.texte for p in passages]),
            documents=[p.texte for p in passages],
            metadatas=[{"source": p.source, **p.meta} for p in passages],
        )

    def rechercher(self, question: str, k: int = 4, filtre: dict | None = None) -> list[Passage]:
        """Les k passages les plus proches de la question."""
        res = self.collection.query(query_embeddings=vectoriser([question]), n_results=k, where=filtre)
        return [Passage(doc, meta["source"], meta) for doc, meta in zip(res["documents"][0], res["metadatas"][0], strict=True)]


def ouvrir_index(nom: str, fabriquer: Any) -> IndexVectoriel:
    """Réutilise l'index s'il existe déjà, sinon le construit (évite de repayer les embeddings)."""
    index = IndexVectoriel(nom)
    if index.collection.count() == 0:
        index.remplir(fabriquer())
    return index


PROMPT_SYSTEME_V0 = """Tu es l'assistant de Nova Rénov, l'agence régionale de la rénovation énergétique de la Région Val d'Orbe.
Tu réponds aux questions des usagers sur les aides de Nova Rénov.
Règles :
- Réponds uniquement à partir des extraits fournis. Si la réponse n'y figure pas, dis que tu ne sais pas.
- Refuse poliment les questions hors du périmètre de Nova Rénov (aides nationales, autres sujets).
- Cite tes sources entre crochets, par exemple [pdf/reglement_intervention_2026.pdf].
- Réponds en français, de façon concise."""


# --------------------------------------------------------------------------
# Base SQLite en lecture seule
# --------------------------------------------------------------------------
LIMITE_LIGNES = 100
DELAI_SQL_S = 5.0


def connexion_lecture_seule() -> sqlite3.Connection:
    """Connexion SQLite ouverte en lecture seule : même une requête mal filtrée ne peut rien modifier."""
    return sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)


def schema_base() -> str:
    """Instructions CREATE TABLE de la base, commentaires compris."""
    with connexion_lecture_seule() as cnx:
        lignes = cnx.execute("SELECT sql FROM sqlite_master WHERE type = 'table'").fetchall()
    return "\n\n".join(sql for (sql,) in lignes)


def extraire_sql(texte: str) -> str:
    """Récupère la requête dans un bloc ```sql ou renvoie le texte nettoyé."""
    if m := re.search(r"```(?:sql)?\s*(.+?)```", texte, re.S | re.I):
        return m[1].strip()
    return texte.strip()


def executer_sql(sql: str) -> dict:
    """Exécute en lecture seule, avec délai maximum et limite de lignes."""
    debut = time.perf_counter()
    with connexion_lecture_seule() as cnx:
        # Interrompt les requêtes trop longues (produit cartésien, etc.)
        cnx.set_progress_handler(lambda: int(time.perf_counter() - debut > DELAI_SQL_S), 10_000)
        curseur = cnx.execute(sql.strip().rstrip(";"))
        lignes = curseur.fetchmany(LIMITE_LIGNES)
        colonnes = [d[0] for d in curseur.description]
    return {"colonnes": colonnes, "lignes": lignes}


# --------------------------------------------------------------------------
# Évaluation : notes automatiques et appel du juge
# --------------------------------------------------------------------------
def normaliser(texte: str) -> str:
    """Minuscules, sans accents ni espaces dans les nombres, pour comparer des mots-clés."""
    texte = unicodedata.normalize("NFKD", texte.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"(?<=\d)[\s.](?=\d{3}\b)", "", texte).replace(",", ".")


def score_mots_cles(reponse: str, elements: list[str]) -> float | None:
    """Part des éléments clés présents dans la réponse (None si la question n'en a pas)."""
    if not elements:
        return None
    texte = normaliser(reponse)
    return sum(normaliser(e) in texte for e in elements) / len(elements)


def juger(question: dict, reponse: str, prompt: str) -> dict:
    """LLM-as-judge : renvoie {'note': 0|1|2, 'justification': ...}.

    Le prompt est obligatoire ici : écrire le prompt du juge est un exercice du bloc 2.
    nova/bloc3.py fournit ensuite le prompt de référence comme valeur par défaut.
    """
    contenu = prompt.format(question=question["question"], attendue=question["reponse_attendue"],
                            comportement=question["comportement_attendu"], reponse=reponse)
    brut = demander(contenu, "Tu es un évaluateur strict.", model=JUGE_MODEL)
    resultat = json.loads(extraire_json(brut))
    if resultat.get("note") not in (0, 1, 2):
        raise ValueError(f"Note du juge invalide : {brut}")
    return resultat


def extraire_json(texte: str) -> str:
    """Le premier objet JSON du texte (les modèles l'entourent parfois de ```json)."""
    m = re.search(r"\{.*\}", texte, re.S)
    if not m:
        raise ValueError(f"Pas de JSON dans la réponse du juge : {texte!r}")
    return m[0]
