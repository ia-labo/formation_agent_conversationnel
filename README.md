# Formation agents conversationnels

Supports et exercices pour construire, pas à pas, un assistant conversationnel sur une base documentaire réelle : du premier RAG jusqu'à un agent multi-outils.

Le fil rouge est **Nova Rénov**, une agence régionale (fictive) de rénovation énergétique. Tous les noms, chiffres et personnes sont inventés. Le détail du corpus est dans [`corpus_nova_renov/README.md`](corpus_nova_renov/README.md).

## Contenu

| Dossier / fichier | Contenu |
|---|---|
| `*.pdf` (racine) | Supports de présentation |
| `notebooks/` | Exercices Python, un notebook par bloc (cellules **À COMPLÉTER**) |
| `notebooks/nova/` | Module de référence réutilisé d'un bloc à l'autre |
| `corpus_nova_renov/` | Pages web, PDF, base SQLite et jeu de test |
| `workflows/` | Workflows n8n de la piste visuelle (à importer dans n8n) |

## Programme

| Notebook | Thème |
|---|---|
| `00_verification` | Vérifier l'environnement (à lancer en premier) |
| `01_premier_rag` | Du LLM seul au premier RAG avec interface web |
| `01b_decoupage_memoire` | Découpage des documents et mémoire de conversation |
| `02_evaluation` | Évaluer un RAG : source, mots-clés, LLM juge |
| `02_rag_ameliore` | Leviers d'amélioration : nettoyage, structure, recherche hybride… |
| `03_text_to_sql` | Text-to-SQL sécurisé et outil MCP |
| `04_agent` | Agent multi-outils (documents, base, calcul) sans framework |

## Installation

Python 3.11 à 3.13.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # puis renseigner LLM_API_KEY
jupyter lab
```

Tout fournisseur compatible avec l'API OpenAI convient (Mistral, Albert API, OpenAI, vLLM, Ollama…) : il suffit d'adapter `LLM_BASE_URL` et les noms de modèles dans `.env`.

Ouvrir ensuite `notebooks/00_verification.ipynb` : chaque cellule doit s'exécuter sans erreur.
