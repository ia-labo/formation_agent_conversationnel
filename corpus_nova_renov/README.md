# Corpus fil rouge — Nova Rénov (organisme fictif)

Nova Rénov est l'agence régionale (fictive) de la rénovation énergétique de la Région Val d'Orbe (fictive).
Elle attribue des aides aux ménages : Prime Nova Isolation (PNI), Prime Nova Chaleur (PNC),
Bonus Sortie de Passoire (BSP), Prêt Nova Zéro (PNZ). Tous les noms, chiffres et personnes sont inventés.

**Objectif :** construire un assistant conversationnel qui répond aux questions des usagers et des agents
à partir de cette base documentaire hétérogène.

## Contenu

| Dossier | Contenu | Usage |
|---|---|---|
| `html/` | 12 pages du site web public (aides, FAQ, démarches, actualités, contact, mentions légales…) | RAG |
| `pdf/` | Règlement d'intervention 2026, règlement 2025 (archive), délibération du CA 2026-014, guide du label Qualité Nova, rapport d'activité 2025 | RAG |
| `db/nova_renov.db` | Base SQLite : `dossiers` (3 680 demandes 2024-2026), `artisans`, `aides`, `departements` | Text-to-SQL, outils d'agent |
| `tests/jeu_de_test.json` / `.csv` | 37 questions avec réponse attendue, éléments clés, sources, type et comportement attendu | Évaluation |
| `dossier_architecture.docx` | Modèle du dossier d'architecture, à remplir en groupe mixte à la fin de chaque débrief | Étude de cas (restitution au bloc 4) |

## Schéma de la base

- `departements(code, nom, chef_lieu)`
- `aides(code, nom, description)`
- `artisans(id, raison_sociale, siret, departement_code, commune, specialite, numero_label, date_label, date_expiration_label)`
- `dossiers(numero, date_depot, departement_code, commune, type_logement, annee_construction, statut_occupant, nb_personnes_foyer, tranche, aide_code, type_travaux, surface_m2, montant_travaux_ttc, montant_accorde, statut, motif_refus, date_decision, date_paiement, artisan_id, etiquette_avant, etiquette_apres)`

Valeurs de `statut` : `depose`, `en_instruction`, `accorde`, `refuse`, `paye`, `abandonne`.
Tranches de revenus : `Azur` (très modestes), `Sauge` (modestes), `Ambre` (intermédiaires), `Ivoire` (supérieurs).
Les dates sont au format texte ISO (`AAAA-MM-JJ`). Données arrêtées au 20/11/2026.

## Jeu de test : types de questions

`doc_simple`, `doc_pdf_seul`, `doc_tableau`, `conflit_version`, `calcul`, `ambigue`, `hors_perimetre`,
`garde_fou`, `sql`, `hybride`. Le champ `comportement_attendu` vaut `repondre`, `demander_precision` ou `refuser`.
