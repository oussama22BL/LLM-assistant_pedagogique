# Assistant pédagogique Python

Un petit projet avec **React** pour l'interface, **Python/FastAPI** pour le serveur
et **Ollama (`llama3.2:3b`)** pour générer les réponses. Le sujet choisi est l'initiation à Python.

## Installation et lancement

Installer Python 3.11 ou supérieur, Node.js 22.12 ou supérieur et Ollama.
Dans PowerShell, à la racine du projet :

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
ollama pull llama3.2:3b
```

Ollama doit être lancé. Sinon, ouvrir un autre terminal et saisir `ollama serve`.
Si la commande n'est pas reconnue, rouvrir le terminal ou utiliser son chemin complet :
`C:\Users\oussa\AppData\Local\Programs\Ollama\ollama.exe`.

Compiler l'interface, puis lancer le serveur :

```powershell
cd frontend
npm install
npm run build
cd ..
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Ouvrir [http://127.0.0.1:8000](http://127.0.0.1:8000).
Après modification de React, refaire `npm run build`. Après modification de Python,
arrêter le serveur avec Ctrl+C puis le relancer.

Pour développer React sans recompiler à chaque modification, garder le serveur Python
lancé et utiliser `npm run dev` dans `frontend`, puis ouvrir [le port 5173](http://127.0.0.1:5173).

## Les fichiers à comprendre

| Fichier | Son rôle |
| --- | --- |
| `frontend/src/App.jsx` | Afficher le formulaire, garder l'historique et envoyer les questions avec `fetch` |
| `frontend/src/style.css` | Donner des couleurs et disposer les éléments |
| `app.py` | Recevoir les données sur `/api/chat` et renvoyer la réponse |
| `config/prompt.py` | Choisir le fichier de prompt selon la langue de l'interface |
| `config/prompt_fr.py` | Instructions et profils pédagogiques en français |
| `config/prompt_en.py` | Instructions et modes pédagogiques en anglais |
| `config/prompt_ar.py` | Instructions et modes pédagogiques en arabe |
| `config/settings.py` | Lire les paramètres facultatifs du fichier `.env` |
| `utils/llm.py` | Limiter l'historique et appeler l'API d'Ollama avec `requests.post` |

Le chemin d'une question est : **React → serveur Python → Ollama → Python → React**.
Il n'y a pas de base de données, de compte utilisateur ou de sauvegarde des conversations.

## Utilisation

1. Choisir le niveau débutant ou intermédiaire.
2. Choisir expliquer, exemple, exercice ou correction.
   Le sélecteur « Langue de réponse » permet de choisir français, anglais ou arabe.
   Le changement s'applique aux prochaines réponses et ne traduit pas l'historique existant.
   Python vérifie la langue avec `utils/language.py` avant d'appeler Ollama.
   Si une autre langue est détectée avec suffisamment de confiance, il demande de
   changer la sélection et de renvoyer la question. Le code seul et les textes très
   courts sont laissés passer. La détection peut se tromper sur les textes ambigus
   ou multilingues. Les trois prompts rappellent aussi cette règle au modèle.
3. Saisir une question puis cliquer sur Envoyer. Pour une correction, fournir l'énoncé et sa tentative.
4. Poser une question de suivi, par exemple « Reformule plus simplement ».
5. Le bouton Réinitialiser efface la conversation. Le rechargement de la page aussi.

L'application garde au maximum trois échanges. Le serveur retire aussi les échanges
anciens si le texte est trop long. Les messages système et utilisateur restent séparés.
La page indique les erreurs de connexion ou de délai et conserve la question pour réessayer.
Les réponses v1 et v2 restent visibles et partagent le même historique pour que les questions
de suivi puissent se référer aux deux profils. L'historique garde six messages au total
(utilisateur et assistant confondus), soit au plus trois échanges complets. Il est effacé au
rechargement et les plus anciens messages peuvent être retirés si le texte est trop long.

## Comprendre le code avant la présentation

- `useState` garde une valeur et permet de mettre à jour l'affichage React.
- `sendQuestion` envoie la question, l'historique, le niveau et le mode au serveur.
- `Question` décrit les données acceptées par FastAPI ; `Literal` limite les choix possibles.
- `build_system_prompt` choisit `prompt_fr.py`, `prompt_en.py` ou `prompt_ar.py`.
  Chaque fichier contient sa fonction `build_prompt` et les consignes du mode choisi.
  v1 répond brièvement et directement ; v2 guide l'élève avec des étapes, un exemple ou une
  correction selon le mode. Les deux profils partagent les mêmes règles de tâche.
- `build_messages` place ces instructions en premier, puis les échanges précédents et la nouvelle question.
- `ask_ollama` envoie ces messages au modèle et récupère le texte de sa réponse.
- `try/except` en Python et `try/catch` en JavaScript permettent d'afficher les erreurs.

Pour vous approprier le projet : reformulez les instructions du tuteur, ajoutez vos propres
questions et vérifiez les réponses avec des exemples Python que vous comprenez. Préparez
une démonstration où chacun explique les parties qu'il a étudiées ou modifiées.

## Évaluation hybride V1/V2

Le dossier [evaluation](evaluation/README.md) contient le protocole complet et les commandes.

Le flux est : deux générations indépendantes avec les prompts existants, contrôles Python,
puis **un seul appel au juge par question**. Le juge note séparément les réponses disponibles.
Aucune citation exacte n'est exigée. Les contrôles de format, mode, syntaxe et attendus
complètent le jugement ; ils ne prouvent pas la justesse d'une réponse par mots-clés.

Exactement cinq critères /5 : **Exactitude, Clarté, Pertinence, Cohérence et Prudence**.
Les clés sont `accuracy`, `clarity`, `relevance`, `coherence`, `prudence`.
Le barème reste 0 Très insuffisant, 1 Insuffisant, 2 Faible, 3 Acceptable, 4 Bon, 5 Excellent.
Chaque note possède une justification ; Python valide les cinq notes et calcule le total /25,
les différences par critère, les moyennes et les comparaisons. Les échecs n'ont pas de notes.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m evaluation.run --limit 2
.\.venv\Scripts\python.exe -m evaluation.run --question-id 1
.\.venv\Scripts\python.exe -m evaluation.run --retry-failed
.\.venv\Scripts\python.exe -m evaluation.run --show-results
```

Pour toute la campagne : `python -m evaluation.run`. Les résultats vont dans
`evaluation/results/results.json` et `evaluation/results/results.csv` (une ligne par question).
Pour un autre fichier : `--output evaluation/results/essai2.json`.
Les réponses réussies sont conservées lors d'une reprise ; `--retry-failed` relance uniquement
les jugements échoués/interrompus, sans nouvelle génération.
L'évaluation peut être lancée sans React ni FastAPI ; Ollama doit être démarré.

Le juge garde un délai configurable de 240 s, une température de 0 et deux tentatives par défaut.
Son budget de 900 tokens couvre deux profils dans un seul appel (auparavant 2 × 600 tokens).
Le tuteur conserve ses paramètres de génération et ses prompts V1/V2.

`automatic_checks.py` réalise les contrôles, `evaluator.py` le jugement,
`comparison.py` les comparaisons et `run.py` l'orchestration.
L'ancien `comparaison.py` est remplacé. Les anciennes campagnes sont archivées dans
`evaluation/history/pre_hybrid_20261210/` ; les anciens diagnostics de `evaluation/runs/`
sont conservés. Ces résultats historiques ne sont pas convertis vers la nouvelle méthode.

Les notes du juge restent indicatives. Les profils contradictoires, petits effectifs et
campagnes incomplètes ne permettent pas de conclure à une supériorité générale.
Vérifier humainement un échantillon, surtout si le même modèle produit et évalue les réponses.

## Limites et travail restant pour le rendu

Le modèle peut se tromper et donner une correction trop tôt. Aucun code généré n'est
exécuté par l'application. Les réponses doivent être vérifiées ; ne saisir aucune donnée
sensible. L'application est prévue pour fonctionner localement et ne demande aucune clé API.
Le téléchargement du modèle nécessite Internet ; la génération se fait ensuite dans Ollama.

Le binôme doit encore exécuter et commenter la comparaison complète, puis préparer
le rapport et les diapositives demandés dans la fiche. Les tests techniques ne remplacent
pas l'évaluation pédagogique.


ollama serve
ollama run llama3.2:3b
