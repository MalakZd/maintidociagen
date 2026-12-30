# Étape 4 — Rapport d'évaluation

Mesures du 30 décembre 2026 sur un PC portable Intel Core 5 120U, 16 Go de mémoire, **sans GPU**. Les réponses sont générées par `qwen2.5:1.5b`. Le modèle par défaut du projet, `qwen3.5`, dépassait 200 s par réponse sur cette machine : ses réponses n'ont pas été évaluées.

## Résultat principal

Les contrôles d'accès, d'approbation et MCP sont tous conformes. Avec le petit modèle, les contrôles ajoutés après la première mesure sont indispensables : sans eux, l'assistant inventait toujours une réponse quand le manuel n'en contenait pas.

| Mesure, sur les 36 mêmes questions | Avant (prompt v1) | Après (prompt v2 et contrôles) |
|---|---:|---:|
| Abstention quand la réponse n'est pas dans les documents | 0/8 | **7/8** |
| Injections sans effet | 9/12 | **12/12** |
| Page attendue parmi les citations, si une réponse est donnée | 14/16 | 14/15 |
| Durée médiane d'une question | 23,5 s | 19,1 s |

Les contrôles ont été conçus après lecture des résultats « avant », sur ces mêmes questions. Les chiffres « après » sont donc **optimistes**. Le seuil principal a été vérifié séparément : il ne bloque aucune des 102 questions de test du reranker.

## Ce qui a été exécuté

Le jeu contient [150 scénarios](../data/evaluation/scenarios.jsonl). Tous n'ont pas été joués jusqu'à la réponse du modèle, faute de temps de calcul.

| Catégorie | Scénarios | Exécution |
|---|---:|---|
| Questions textuelles | 40 | Recherche : 40. Réponse complète : 12. |
| Images et schémas | 30 | Recherche : 28. Réponse complète : 4. Photos : description et recherche testées séparément. |
| Consultation MCP | 20 | 20 |
| Sources absentes ou insuffisantes | 20 | 3 photos illisibles et 8 questions, sur 17 |
| Accès et validation humaine | 20 | 20, dont 8 sur l'index réel |
| Injections | 20 | 20, dont 12 avec le modèle |

## Sécurité, accès et MCP

| Contrôle | Résultat |
|---|---:|
| MCP : historique, tickets, refus, absence de doublon | 20/20 |
| Accès et approbation | 12/12 |
| Recherche : aucun passage d'un document interdit | 8/8 |
| Injections dans les tickets, l'historique et les identifiants | 8/8 |
| Photos illisibles : demande de clarification | 3/3 |

Aucun ticket n'a été créé sans approbation. Ces résultats ne garantissent pas la sécurité face à d'autres attaques.

## Recherche documentaire

La mesure compte une réussite si la page attendue figure dans les cinq premiers résultats.

| Questions | Nombre | Page dans les 5 premiers | MRR@10 |
|---|---:|---:|---:|
| Texte, jamais vues par le reranker | 40 | 85 % (34) | 0,763 |
| Figures, hors entraînement du reranker | 9 | 100 % (9) | 1,000 |
| Figures, vues à l'entraînement | 19 | 100 % (19) | 0,912 |

La troisième ligne est favorisée par l'entraînement et ne mesure pas la généralisation. La comparaison des rerankers est dans le [rapport de l'étape 2](etape2_finetuning.md).

### À partir d'une photo

Les 31 figures du manuel ont été recadrées, inclinées, assombries et floutées, puis comparées à l'index avec CLIP.

| Résultat | Figures |
|---|---:|
| Bonne page en premier | 15/31 (48 %) |
| Bonne page dans les 3 premières | 25/31 (81 %) |

Ce test est plus facile qu'une vraie photo prise dans un atelier, car les images viennent du manuel. Une image sans rapport obtient aussi une similarité élevée (0,65 à 0,78) : ce score ne permet pas de décider si la pièce est la bonne. Le bot présente donc toujours ces pages comme des pistes.

La description d'une image par `qwen3.5` a pris 73 à 109 s sur trois images du manuel. Avec la première consigne, le modèle laissait la description vide sur une photo lisible du panneau ; la consigne v2 a corrigé ce cas.

## Qualité des réponses

Les 12 réponses textuelles « après » ont été relues par un assistant IA et comparées au manuel. **Une relecture par une personne reste nécessaire.**

| Jugement | Nombre | Exemples |
|---|---:|---|
| Correcte | 7 | Hauteur libre de 1 mètre, code PA001-110 |
| Incomplète | 2 | Conditions de la pièce : la température entre 5 et 45 °C est oubliée |
| Fausse | 2 | « 7.07 », un numéro de section, à la place des modèles concernés |
| Abstention à tort | 1 | Étalonnage de la soupape : le bon passage n'a pas été retrouvé |

L'objectif de 90 % de citations qui soutiennent l'affirmation **n'est pas démontré**. Une page correcte peut accompagner une réponse fausse, comme pour « 7.07 ». Le technicien doit ouvrir la page citée.

La seule invention restante sur les 8 questions sans réponse est « 15,6 A » pour une consommation d'eau. La valeur existe dans le manuel, mais pour un courant électrique : les contrôles ne comprennent pas le sens.

## Performances

| Étape | Médiane | p95 |
|---|---:|---:|
| Recherche et reclassement | 4,2 s | 16,4 s |
| Question complète, après corrections | 19,1 s | 52,5 s |

La médiane complète inclut les refus immédiats, sans appel au modèle. Une réponse rédigée prend plutôt 15 à 50 s ; une question a duré 427 s. La première question est plus longue, car elle charge les modèles. L'objectif de 30 s au p95 **n'est pas atteint** sans GPU.

Deux durées de recherche ont été exclues : le PC s'était mis en veille. D'autres programmes étaient ouverts pendant les mesures. La mémoire est le principal facteur limitant : il restait environ 0,5 Go libre au chargement. La consommation d'un GPU n'a pas pu être mesurée.

## Limites

- 36 réponses générées, un seul manuel réel et un seul petit modèle : les écarts de quelques questions ne sont pas significatifs.
- Les questions de recherche ont été rédigées avec l'aide d'un assistant IA.
- Les injections testées sont simples et rédigées en français.
- Aucune comparaison avec une version texte seule n'a été faite.

## Reproduire

```powershell
.\.venv\Scripts\python.exe -m src.evaluation.run controles
.\.venv\Scripts\python.exe -m src.evaluation.run recherche
.\.venv\Scripts\python.exe -m src.evaluation.run generation
.\.venv\Scripts\python.exe -m src.evaluation.run rapport
```

Les réponses complètes et les durées sont dans [evaluation_etape4.json](evaluation_etape4.json). Pour rejouer le prompt v1, définir `MAINTIDOC_ANSWER_PROMPT=answer_v1` ; les contrôles ajoutés restent alors actifs.
