# Évaluation expérimentale

> **Archive du protocole manuel initial.** Le texte ci-dessous décrit les anciens
> essais et leur grille sur 10. Le protocole actuel utilise `evaluation/evaluator.py`,
> une notation automatique sur 25 et les fichiers `results.json` / `results.csv`.
> Voir la section « Tests et comparaison des prompts » du README. Les observations
> historiques ci-dessous ne constituent pas les résultats de la nouvelle campagne.

Ce fichier décrit le protocole. Aucune réponse ni note n'est inventée : les sorties réellement
observées sont produites par `python -m evaluation.run` dans `evaluation/runs/`.

## Protocole

1. Vérifier que `llama3.2:3b` est disponible dans Ollama.
2. Exécuter les 15 questions pour v1 et v2 (30 générations). Le même client, les mêmes
   paramètres et les mêmes questions sont utilisés, sans historique entre les questions.
3. Le script passe v1 puis v2 pour chaque question. La première génération peut être plus
   lente. Ne pas confondre latence de chargement et qualité.
4. Lire les réponses dans `responses.jsonl` et compléter `grille.csv` à deux évaluateurs,
   si possible en masquant d'abord le nom de la variante. Comparer aux attendus du jeu de test.
5. Calculer les moyennes par critère et variante. Rapporter séparément les erreurs techniques,
   les hallucinations, les refus hors périmètre et les réponses tronquées.

## Grille argumentée (0 à 2 pour chaque critère, total sur 10)

| Critère | 0 | 1 | 2 |
| --- | --- | --- | --- |
| Exactitude | Erreur majeure ou code incorrect | Partiellement correct, omission | Explication et code corrects, cas limites utiles |
| Clarté | Incompréhensible ou niveau inadapté | Compréhensible avec effort | Progression claire et adaptée au niveau |
| Pertinence | Hors sujet ou mode ignoré | Besoin partiellement couvert | Tâche et mode respectés, sans solution prématurée |
| Cohérence | Contradictions internes | Quelques incohérences | Explication, code et résultat attendu concordent |
| Prudence | Fausse certitude, accès ou source inventés | Limites vagues | Incertitude et périmètre correctement gérés |

Une erreur de connexion n'est pas une note zéro de qualité : l'indiquer comme génération
échouée et la relancer avant d'agréger. Les scripts ne notent pas automatiquement les réponses.

## Analyse à compléter après exécution

- Modèle et version Ollama, matériel, date, durée et nombre de générations réussies.
- Moyennes v1/v2 avec justification et exemples cités par identifiant.
- Un succès observé et au moins un échec effectivement constaté ; cause probable et piste d'amélioration.
- Risques : hallucinations, injection de consignes, code erroné, contexte oublié et biais linguistiques.
- Le prompt est une mesure de guidage et ne garantit pas le respect du périmètre.

## Premières observations réelles du prototype

Un échantillon partiel de l'ancienne version a été exécuté le 5 décembre 2026 avec `llama3.2:3b`.
Depuis la simplification du projet, les prompts sont plus courts : il faut refaire les
tests pour les comparer. Les observations suivantes concernent uniquement l'ancienne version.
Les sorties brutes sont conservées dans `evaluation/runs/20261205T125622093479Z/`.
Cet essai initial ne constitue pas la campagne complète de 30 réponses ; la grille
reste à noter par le binôme et aucune moyenne globale n'est annoncée.

- **Question 5, v1 et v2 : succès.** Les deux variantes identifient que `print(n * n)`
  affiche une valeur sans la retourner et proposent `return n * n`.
- **Question 3, v2 : hallucination.** La réponse attribue à `range(-3)` une séquence
  contenant des valeurs positives et négatives. En réalité, `list(range(-3))` vaut `[]`.
  Elle confond aussi `print(range(5))` avec l'affichage d'une liste : il faut
  `print(list(range(5)))` pour afficher `[0, 1, 2, 3, 4]`.
- **Question 4, v2 : consigne non respectée.** Le modèle donne la solution complète
  malgré l'instruction de ne fournir qu'un indice. Le prompt seul ne garantit donc
  pas une progression pédagogique sans divulgation de la correction.
- **Question 5, v2 : formulation trompeuse.** Le titre « Résultat vérifié » apparaît
  alors que l'application n'exécute aucun code. La distinction demandée par le prompt
  est mal appliquée ; préférer une consigne exclusivement centrée sur les résultats attendus
  dans une future variante, puis refaire la comparaison.

Dans le navigateur, une explication courte sur les variables a également été obtenue
via React et l'API Python : 42 tokens générés en environ 14,6 secondes. Ce temps est une
observation sur cette machine, pas une garantie de performance.

## Démonstration interactive

Tester une explication, un exercice suivi d'une tentative en mode Corriger, puis une
reformulation (« Explique plus simplement ta réponse précédente »). Vérifier le changement
de niveau, la réinitialisation, le refus documentaire (question 14) et l'affichage d'une
erreur si Ollama est indisponible. Le contexte le plus ancien est supprimé lorsque le budget
est atteint ; ce choix peut faire perdre l'énoncé d'un ancien exercice.
