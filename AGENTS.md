# AGENTS.md

Instructions for agents working in this repository.

## Core Boundary

PDD is the documentation engine. Do not turn this repository into a chatbot
application. Chat applications must consume PDD artifacts through files or API
adapters.

## Required Constraints

- Preserve `.pdd/` artifact contracts unless a migration is documented.
- Keep generated docs source-grounded through inventory and source-map files.
- Do not add project-specific branding, pages, or question banks to `src/pdd`.
- Do not create a parallel documentation engine in examples or chat adapters.
- Keep new files focused and normally below 200 lines.

## Verification

Run:

```bash
python -m pip install -e ".[test]"
python -m pytest
pdd rule --repo .
pdd inventory --repo examples/minimal-repo --out /tmp/pdd/inventory.json
pdd generate --inventory /tmp/pdd/inventory.json --out /tmp/pdd/docs
pdd review --docs /tmp/pdd/docs --inventory /tmp/pdd/inventory.json --out /tmp/pdd/review
```


## Progressive disclosure (PDD)

Open the generated map at [docs/pdd/tree/INDEX.md](docs/pdd/tree/INDEX.md) after
running `pdd map` in this checkout. Use [src/pdd/AGENTS.md](src/pdd/AGENTS.md) to
find the relevant package or command, and [tests/AGENTS.md](tests/AGENTS.md) to
find its acceptance tests. Read the nearest branch rules before editing. Add
rules where they apply and update branch entry points when a public path changes.

## RÈGLE IMPÉRATIVE — CODE PUR, PARAMÈTRES, RESSOURCES ET DÉCISIONS PDD

Dans le code, y compris les fragments exécutés d’un fichier mixte, n’écris aucun commentaire ni en-tête, même temporaire, généré ou en fin de ligne. Aucun TODO, justification, historique, renvoi, annotation de revue ou explication déguisée en chaîne inerte. Conserve les littéraux indispensables au programme. Aucun texte externalisable ne reste dans le code.

Suis chaque valeur jusqu’à ses lecteurs finaux et à leur sortie. Compare les usages avec et sans le fragment, en isolant toute dépendance artificielle introduite par un chargeur. Aucun de ces indices ne suffit à lui seul, qu’il s’agisse d’une extension, d’une expression régulière, d’une lecture ou d’une présence dans un schéma. Sépare les parties mixtes. Si l’effet reste inconnu, préserve, signale et bloque.

Place les réglages externalisables dans des fichiers dédiés validés. Préserve les données structurelles exécutables et les contrats publics. Livre uniquement les textes opérationnels démontrés en ressources métier versionnées, lues explicitement par leur consommateur ou transformées en artefacts hors du code applicatif. Protège les usages réels des consignes IA, outils MCP, aides CLI et gabarits d’actes. Ne transporte jamais ces textes par `__doc__` ou par réinjection dans le code.

Consigne toute prose de développeur, explication pure, justification et historique dans PDD hors du produit et sur GitHub, avec l’avant, l’après, les choix et leurs motifs. Ne réinjecte cette documentation ni dans le code ni à l’exécution, même par JSON, affectation, docstring, décorateur, métadonnée ou générateur. Construis séparément la documentation à publier. Vérifie que le produit démarre et assure ses usages sans PDD ni fichier documentaire. Après preuve, retire les lecteurs, dépendances et ressources devenus inutiles.

L'objectif est zéro dans toutes les zones de code de l’arbre (tests, scripts, migrations, fragments exécutés des gabarits, code généré et ajouts humains directs). Les **shebangs et directives écrits en syntaxe de commentaire ou d'en-tête comptent dans le zéro**, sans exception. Un format non analysable n'est jamais vert par défaut. Aucune exception globale, aucune liste blanche, aucune exclusion silencieuse, aucune dérogation au zéro, aucune règle manuelle dispensant du zéro et aucune voie d'urgence donnant un faux vert ne sont autorisées.

Tout conflit avec une syntaxe, un mécanisme d'exécution ou une obligation de conservation constitue un blocage à documenter et résoudre sans suppression aveugle. Déplace les configurations d'analyseurs hors source et utilise un lanceur externe ou un point d'entrée natif pour conserver l'exécution directe, puis prouve l'équivalence par le consommateur réel. Si aucune alternative sûre n'existe, maintiens un blocage explicite sans destruction et refuse de déclarer ce périmètre conforme. Lis les sources, les appels, les tests et la version réellement exécutée avant d'affirmer comment le système fonctionne. Le code dit quoi et comment. PDD et GitHub conservent le pourquoi. Cette règle vaut pour l'auteur, les réviseurs, les générateurs, les sous-agents et tous les projets.
