# Évaluation hybride de l'assistant pédagogique

Le système combine des contrôles Python, un jugement qualitatif commun aux deux
réponses et des calculs Python. Aucun code généré n'est exécuté. Aucun score n'est
créé pour remplacer une erreur technique.

## Architecture

| Fichier | Rôle |
| --- | --- |
| `questions_test.json` | Dataset actuel de 30 questions, conservé |
| `automatic_checks.py` | Format, signaux de mode, indices de couverture des attendus et syntaxe des blocs Python |
| `evaluator.py` | Un appel au juge pour les réponses disponibles, validation JSON, notes et justifications |
| `comparison.py` | Totaux, différences par critère, statistiques et rapport |
| `run.py` | Générations indépendantes, orchestration, sauvegarde, reprise et CSV |
| `results/` | Campagne hybride courante : `results.json` et `results.csv` |
| `history/pre_hybrid_20261210/` | Résultats et analyse des anciennes méthodes, archivés sans conversion |
| `runs/` | Anciens essais bruts et diagnostics réels, conservés pour traçabilité |

L'ancien `comparaison.py` a été remplacé par `comparison.py` et son cache supprimé.
Il n'existe plus d'implémentation concurrente du juge individuel avec citations obligatoires.
Les tests existants de l'évaluation ont été réécrits ; les sources de l'application,
le client Ollama et les prompts V1/V2 restent conservés.

## Déroulement d'une question

1. Construire V1 avec le prompt existant et une conversation vide, puis générer sa réponse.
2. Faire la même chose pour V2, sans lui montrer V1 ni son historique.
3. Vérifier les deux réponses avec Python. Une réponse vide, non textuelle, sous le
   seuil explicite `min_length`, ou contenant une erreur du service n'est pas notée.
4. Envoyer en **un appel au juge** : question, niveau, mode, langue, attendus, signaux
   Python et réponses disponibles. Le juge note chacune indépendamment et compare
   leurs qualités et limites. Il ne doit fournir aucune citation exacte obligatoire.
5. Valider les cinq notes et justifications. Python recalcule les totaux sur 25,
   détermine les écarts par critère et exporte les résultats.

Cela représente **3 appels principaux par question**, soit 90 pour les 30 questions,
hors reprises et nouvelles tentatives. Si une génération échoue, seule la réponse
disponible est notée. Si les deux échouent, le juge est ignoré.

## Grille : exactement cinq critères

| Critère | Clé | Évaluation |
| --- | --- | --- |
| Exactitude | `accuracy` | Correction technique et pédagogique |
| Clarté | `clarity` | Explications compréhensibles et adaptées au niveau |
| Pertinence | `relevance` | Réponse directe, attendus, mode et consignes respectés |
| Cohérence | `coherence` | Organisation logique et absence de contradictions |
| Prudence | `prudence` | Absence d'inventions, d'accès prétendus et de fausses certitudes |

Chaque critère est un **entier de 0 à 5** : 0 Très insuffisant, 1 Insuffisant,
2 Faible, 3 Acceptable, 4 Bon, 5 Excellent. Total calculé par Python : **/25**.
Chaque note doit avoir une justification. Les points forts et faibles sont conservés.
Un total fourni malgré la consigne par le juge est ignoré, recalculé et signalé
s'il est incohérent. Une note manquante, booléenne, décimale ou hors limites invalide
le jugement ; elle n'est jamais complétée par défaut.

## Ce que Python vérifie réellement

Les contrôles ne prétendent pas comprendre ou prouver toutes les propriétés du texte :

- Format et seuil `min_length` facultatif : contrôles déterministes.
- Blocs de code : `ast.parse` vérifie la syntaxe et repère certaines constructions,
  notamment une addition numérique ou une concaténation de littéraux. Aucun `exec`.
  Un fragment incomplet peut être pédagogique : une erreur de syntaxe reste un signal.
- Mode : repérage d'un exercice introduisant une explication, d'un exemple non repéré,
  d'une éventuelle solution dévoilée ou d'une correction non repérée. Ces indices
  ne décident pas seuls du respect du mode et ne déclenchent aucun plafond de note.
- Attendus : segmentation prudente du champ `expected`, puis indices lexicaux
  `observed`, `partial`, `not_observed` ou `unknown`. Un mot présent ne prouve pas la
  vérité ; une absence peut correspondre à une formulation équivalente.

On peut fournir `expected_elements: ["point 1", "point 2"]` dans une question pour
une décomposition explicite. Le texte intégral `expected` reste transmis au juge.
Les anciennes limites des citations exactes ne s'appliquent plus.

## Commandes PowerShell

Depuis la racine, environnement virtuel activé et Ollama démarré :

```powershell
# Campagne complète, V1 et V2
python -m evaluation.run

# Une question précise ou un premier lot
python -m evaluation.run --question-id 1
python -m evaluation.run --limit 2

# Reprendre seulement les jugements échoués/interrompus, sans régénérer
python -m evaluation.run --retry-failed

# Dataset ou campagne distincte
python -m evaluation.run --dataset evaluation/questions_test.json --output evaluation/results/essai2.json

# Afficher le rapport existant sans appeler le modèle
python -m evaluation.run --show-results
python -m evaluation.comparison
python -m evaluation.comparison --results evaluation/results/essai2.json

# Tests techniques, sans Ollama
python -m unittest discover -s tests -v
```

Le serveur FastAPI et React ne sont pas nécessaires pour évaluer. Sans activation,
remplacer `python` par `.\.venv\Scripts\python.exe`.

La relance normale reprend les générations manquantes et les jugements inachevés.
Les étapes déjà réussies sont réutilisées. `--retry-failed` ne refait aucune génération,
ne remplace aucune réponse et ne rappelle pas le juge pour un jugement réussi.
Une question sans réponse disponible reste en échec de génération : relancer sans
ce drapeau pour réessayer sa génération. Un lot initial `--limit 2` peut être complété
en relançant sans limite. Ne pas exécuter deux processus sur le même fichier de sortie.

Le changement de dataset, prompts, versions sélectionnées ou configuration rend un
checkpoint incompatible : utiliser un nouveau chemin `--output`, sans mélanger les notes.
Les archives des anciennes méthodes ne sont pas des checkpoints hybrides.

## Configuration et performances

Le tuteur conserve `llama3.2:3b`, température 0,2, contexte 4096 et sortie maximale
500 tokens. Les prompts français, anglais et arabe restent inchangés. Les questions
avancées sont en français : les prompts anglais/arabe existants n'ont que deux niveaux.

Le juge conserve une température 0 et un timeout indépendant de 240 secondes :

```dotenv
EVALUATOR_TIMEOUT=240
EVALUATOR_MAX_TOKENS=900
EVALUATOR_MAX_ATTEMPTS=2
# Facultatif : autre modèle déjà installé
# EVALUATOR_MODEL=llama3.2:3b
```

Le budget de 900 tokens est justifié par les **deux profils** dans une même sortie,
au lieu de deux appels à 600 tokens (1200 au total). Les justifications sont courtes
(100 caractères), deux points forts/faibles maximum et une comparaison brève.
Le timeout n'augmente pas indéfiniment. `--judge-attempts` accepte 1 à 3 tentatives ;
`--attempts` règle celles du tuteur (1 à 5, défaut 3). Toute sortie tronquée reste une
erreur explicite. Les logs indiquent question, version, tentative, durée et état final.
Les métriques de durée d'Ollama sont conservées en nanosecondes ; les durées du script
sont en secondes. Les paramètres d'un script déjà lancé nécessitent son redémarrage.

## Résultats, comparaisons et erreurs

Le JSON conserve métadonnées, paramètres, réponses, prompts utilisés, contrôles
automatiques, notes, justifications, totaux recalculés, points forts/faibles, avis du
juge, comparaison Python, durées et erreurs. La sauvegarde JSON est atomique après
chaque génération et chaque jugement, y compris en cas de Ctrl+C.

Le CSV contient **une ligne par question**, avec les colonnes `v1_accuracy` à
`v1_prudence`, `v1_total`, leurs équivalents V2, les justifications, les réponses,
les contrôles, la différence V2−V1, `better_version`, `status` et les erreurs.
Les cellules de notes restent vides en cas d'échec ; un vrai score zéro reste zéro.
Si Excel bloque l'export, le JSON reste conservé : fermer le CSV et relancer.

États finaux : `ok`, `partial` (une seule version évaluée), `generation_failed`,
`evaluation_failed`. Le juge ne note jamais une version absente. Les statistiques
excluent les erreurs et affichent leurs dénominateurs ; l'écart moyen n'utilise que
les paires réussies. Une égalité des totaux peut masquer des profils différents :
les cinq écarts sont toujours conservés et les compromis signalés.

Le meilleur total par question est descriptif ; l'avis qualitatif du juge est
conservé séparément, même s'il diverge. Un avantage global n'est annoncé qu'à partir
de cinq paires complètes et sans critère moyen défavorable. Ce seuil n'est pas un
test de significativité. Un LLM peut rester indulgent ou biaisé, notamment en évaluant
ses propres réponses : vérifier humainement un échantillon et les points litigieux.

## Vérifications effectuées lors de la refactorisation

- Suite complète : **66 tests techniques réussis**, sans Ollama dans les tests unitaires.
  Elle couvre les 12 cas demandés, le nombre d'appels, l'indépendance des générations,
  la reprise après interruption et la sauvegarde malgré un export CSV bloqué.
- Vérification SHA-256 : les quatre fichiers `config/prompt*.py` sont strictement
  identiques à leur état avant refactorisation.
- Essai réel : **une question**, deux réponses historiques réelles dont les prompts
  et paramètres ont été contrôlés, puis **un appel au nouveau juge**, réussi à la
  première tentative en **157,471 secondes**. Ollama a produit 462 tokens, sans
  troncature ni validation par citation exacte. Le résultat figure dans `results/`.
- La provenance de chaque réponse réutilisée est indiquée dans `generation_origin` ;
  aucune nouvelle durée de génération n'a été inventée. Le test n'est pas une nouvelle
  génération complète ni une campagne de 30 questions.
- Les fichiers JSON/CSV réels ont été relus : une ligne, cinq notes par version,
  totaux recalculés cohérents. Une relance de la question 1 et l'affichage du rapport
  ont été vérifiés sans nouvel appel au modèle.

L'essai réel valide le parcours technique. Il ne démontre pas la qualité pédagogique
des notes ni une supériorité globale de V1/V2. La campagne complète et sa revue humaine
restent à réaliser.

## Nettoyage et traçabilité

`history/pre_hybrid_20261210/` conserve les six anciens fichiers : anciens résultats
JSON/CSV, deux campagnes interrompues/échouées et `resultat.md` (protocole manuel sur 10).
Les diagnostics réels dans `runs/` restent utiles pour comprendre les timeouts et
les erreurs de citation. Aucune de ces anciennes notes n'est convertie ni présentée
comme un résultat hybride. Seul le cache de l'ancien module a été supprimé ; le module
de comparaison a été renommé et réécrit pour la nouvelle structure.
