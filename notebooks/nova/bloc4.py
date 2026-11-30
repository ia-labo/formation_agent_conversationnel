"""À distribuer au début du bloc 4.

Contient l'outil de calcul de prime (règlement 2026 et délibération 2026-014),
exposé à l'agent. Les autres outils de l'agent viennent de nova/bloc3.py
(recherche hybride) et de nova/correction_sql.py (Text-to-SQL).
"""

from __future__ import annotations

PNI_TAUX_2026 = {"Azur": 25, "Sauge": 20, "Ambre": 12, "Ivoire": 0}
PNI_SURFACE_MAX = {"murs": 100, "combles": 120, "planchers bas": 80}
PNI_PLAFOND_AVANT_AVRIL = 6_000
PNI_PLAFOND_DEPUIS_AVRIL = {"Azur": 7_500, "Sauge": 7_500, "Ambre": 6_000, "Ivoire": 0}
PNC_2026 = {
    "PAC air/eau": {"Azur": 5_000, "Sauge": 4_000, "Ambre": 3_000, "Ivoire": 0},
    "PAC géothermique": {"Azur": 11_000, "Sauge": 9_000, "Ambre": 6_000, "Ivoire": 0},
    "Chaudière biomasse": {"Azur": 7_000, "Sauge": 5_500, "Ambre": 3_000, "Ivoire": 0},
}
BSP_2026 = {"Azur": 1_500, "Sauge": 1_500, "Ambre": 1_000, "Ivoire": 1_000}
ECRETEMENT_PCT = {"Azur": 90, "Sauge": 75, "Ambre": 60, "Ivoire": 40}
DATE_DELIBERATION = "2026-04-01"


def _prime_isolation(tranche: str, surfaces: dict, date_depot: str) -> tuple[float, list[str]]:
    detail, total_m2 = [], 0
    for poste, m2 in surfaces.items():
        retenu = min(m2, PNI_SURFACE_MAX[poste])
        detail.append(f"{poste} : {m2} m², {retenu} m² retenus (plafond {PNI_SURFACE_MAX[poste]} m²)")
        total_m2 += retenu
    prime = total_m2 * PNI_TAUX_2026[tranche]
    plafond = PNI_PLAFOND_DEPUIS_AVRIL[tranche] if date_depot >= DATE_DELIBERATION else PNI_PLAFOND_AVANT_AVRIL
    detail.append(f"{total_m2} m² × {PNI_TAUX_2026[tranche]} €/m² = {prime} €, plafond {plafond} €")
    return min(prime, plafond), detail


def _bonus_passoire(tranche: str, statut_occupant: str, date_depot: str) -> tuple[float, list[str]]:
    if statut_occupant == "proprietaire_bailleur" and date_depot < DATE_DELIBERATION:
        return 0, ["Bailleurs éligibles seulement pour les dossiers déposés depuis le 1er avril 2026"]
    return BSP_2026[tranche], [f"Forfait Bonus Sortie de Passoire {tranche} : {BSP_2026[tranche]} €"]


def _ecreter(prime: float, tranche: str, cout_ttc: float | None, autres_aides: float) -> tuple[float, str]:
    if cout_ttc is None:
        return prime, f"Écrêtement non vérifié : coût TTC inconnu (plafond {ECRETEMENT_PCT[tranche]} % du TTC)"
    maximum = cout_ttc * ECRETEMENT_PCT[tranche] / 100 - autres_aides
    if prime <= maximum:
        return prime, f"Sous le plafond d'écrêtement ({ECRETEMENT_PCT[tranche]} % de {cout_ttc} € TTC)"
    return max(maximum, 0), f"Écrêtée à {ECRETEMENT_PCT[tranche]} % de {cout_ttc} € TTC"


def calculer_prime(aide: str, tranche: str, date_depot: str, surfaces: dict | None = None,
                   equipement: str | None = None, cout_ttc: float | None = None,
                   statut_occupant: str = "proprietaire_occupant", autres_aides: float = 0) -> dict:
    """Montant d'une prime selon le règlement 2026 et la délibération 2026-014.

    Huit paramètres : c'est la signature exposée telle quelle au LLM comme outil,
    la regrouper dans un objet rendrait la description de l'outil moins lisible.
    """
    if not date_depot.startswith("2026"):
        raise ValueError("Seul le barème 2026 est géré par cet outil.")
    # Règlement 2026, art. 2 : les bailleurs sont aidés au barème Ambre quelle que soit leur tranche
    bareme = "Ambre" if statut_occupant == "proprietaire_bailleur" else tranche
    if aide == "PNI":
        prime, detail = _prime_isolation(bareme, surfaces or {}, date_depot)
    elif aide == "PNC":
        prime, detail = PNC_2026[equipement][bareme], [f"Forfait {equipement} au barème {bareme}"]
    elif aide == "BSP":
        prime, detail = _bonus_passoire(bareme, statut_occupant, date_depot)
    else:
        raise ValueError(f"Aide inconnue : {aide}")
    if prime == 0:
        return {"montant": 0, "detail": detail + [f"Tranche {tranche} non éligible ou montant nul"]}
    montant, note = _ecreter(prime, tranche, cout_ttc, autres_aides)
    return {"montant": round(montant, 2), "detail": detail + [note]}
