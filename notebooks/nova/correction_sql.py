"""À distribuer pendant le bloc 3, une fois l'étape 3 « Fiabiliser » terminée,
avant la piste B (serveur MCP), qui en a besoin.

Contient la correction du Text-to-SQL fiabilisé : garde-fou et boucle de correction.
"""

from __future__ import annotations

import re
import sqlite3

from nova.bloc3 import DEFINITIONS_METIER, EXEMPLES_SQL, PROMPT_SQL
from nova.commun import demander, executer_sql, extraire_sql, schema_base

TABLES_AUTORISEES = {"dossiers", "artisans", "aides", "departements"}


def requete_autorisee(sql: str) -> tuple[bool, str]:
    """Garde-fou applicatif : SELECT unique sur les tables autorisées."""
    propre = sql.strip().rstrip(";").strip()
    if ";" in propre:
        return False, "une seule requête autorisée"
    if not re.match(r"(?is)^(with|select)\b", propre):
        return False, "seules les requêtes SELECT sont autorisées"
    if re.search(r"(?i)\b(insert|update|delete|drop|alter|create|attach|pragma|replace|vacuum)\b", propre):
        return False, "mot-clé interdit"
    tables = {t.lower() for t in re.findall(r"(?i)\b(?:from|join)\s+([a-z_]+)", propre)}
    if not tables <= TABLES_AUTORISEES:
        return False, f"tables non autorisées : {sorted(tables - TABLES_AUTORISEES)}"
    return True, "ok"


def generer_sql(question: str, erreur_precedente: str = "") -> str:
    prompt = PROMPT_SQL.format(schema=schema_base(), definitions=DEFINITIONS_METIER, exemples=EXEMPLES_SQL)
    consigne = question if not erreur_precedente else f"{question}\n\n{erreur_precedente}"
    return extraire_sql(demander(consigne, prompt))


def text_to_sql(question: str, essais: int = 2) -> dict:
    """Question -> SQL -> résultat, avec garde-fous et boucle de correction."""
    erreur = ""
    for _ in range(essais + 1):
        sql = generer_sql(question, erreur)
        if sql.upper().startswith("REFUS"):
            return {"refus": True, "sql": None}
        ok, raison = requete_autorisee(sql)
        if not ok:
            erreur = f"Ta requête précédente a été bloquée ({raison}) :\n{sql}\nCorrige-la."
            continue
        try:
            return {"sql": sql, **executer_sql(sql)}
        except sqlite3.Error as exc:
            erreur = f"Ta requête précédente a échoué ({exc}) :\n{sql}\nCorrige-la."
    return {"erreur": erreur, "sql": sql}
