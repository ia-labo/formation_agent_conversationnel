"""Briques communes de la formation Nova Rénov.

Le paquet est distribué par morceaux, pour que les corrections n'arrivent
qu'une fois l'atelier correspondant terminé :

    commun.py          dès le début (configuration, LLM, index, base, évaluation)
    bloc2.py           début du bloc 2 : correction du bloc 1 + outils du bloc 2
    bloc3.py           début du bloc 3 : correction du bloc 2 + outils du bloc 3
    correction_sql.py  bloc 3, après l'étape « Fiabiliser » et avant la piste B
    bloc4.py           début du bloc 4 : outil de calcul de prime

Les notebooks écrivent toujours `nova.X` : ce fichier remonte au niveau du paquet
les noms de tous les morceaux présents. Un participant en retard sur un atelier
reçoit le morceau suivant et peut attaquer le bloc d'après.
"""

from importlib import import_module
from importlib.util import find_spec
from typing import Any

from nova.commun import *

# Dans l'ordre : un morceau peut redéfinir un nom d'un morceau précédent
# (bloc3.juger ajoute le prompt de référence par défaut).
LIVRAISONS = {
    "bloc2": "début du bloc 2",
    "bloc3": "début du bloc 3",
    "correction_sql": "bloc 3, après l'étape « Fiabiliser »",
    "bloc4": "début du bloc 4",
}
PRESENTS = [nom for nom in LIVRAISONS if find_spec(f"nova.{nom}") is not None]

for _nom in PRESENTS:
    globals().update({cle: val for cle, val in vars(import_module(f"nova.{_nom}")).items()
                      if not cle.startswith("_")})


def __getattr__(nom: str) -> Any:
    """Appelé seulement pour un nom absent : dit quel morceau n'a pas encore été distribué."""
    manquants = [f"nova/{m}.py ({moment})" for m, moment in LIVRAISONS.items() if m not in PRESENTS]
    if not manquants:
        raise AttributeError(f"module 'nova' has no attribute {nom!r}")
    raise AttributeError(f"nova.{nom} introuvable. Fichiers pas encore distribués : {', '.join(manquants)}. "
                         "Le demander au formateur s'il est temps.")
