# Étape 2 — Adaptation du reranker et rapport comparatif

Ce document couvre les livrables L2.3 (jeu de données d'adaptation), L2.4 (reranker adapté et versionné) et L2.5 (rapport comparatif des métriques). Le modèle vision-langage reste inchangé, comme le prévoit le périmètre.

## Résultat principal

Sur les 102 questions de test, aucune n'ayant servi à l'entraînement ni au choix de l'époque, le reranker adapté **améliore le classement par rapport au reranker d'origine**, pour les deux jeux de candidats mesurés.

| Candidats | Configuration | nDCG@5 | MRR@10 | Recall@5 |
|---|---|---:|---:|---:|
| Liste de l'application (fusion RRF, 13,5 candidats en moyenne) | Sans reranker | 0,587 | 0,558 | 0,768 |
| | Reranker d'origine | 0,745 | 0,772 | 0,792 |
| | **Reranker adapté** | **0,797** | **0,824** | **0,835** |
| BGE-M3 top 20, tous types | Sans reranker | 0,747 | 0,766 | 0,827 |
| | Reranker d'origine | 0,776 | 0,811 | 0,807 |
| | **Reranker adapté** | **0,812** | **0,849** | **0,842** |

Écart entre le reranker adapté et le reranker d'origine, avec un intervalle bootstrap apparié à 95 % (2 000 tirages) :

| Candidats | nDCG@5 | MRR@10 | Questions améliorées / dégradées (MRR) |
|---|---|---|---|
| Liste de l'application | +0,051 [0,022 ; 0,087] | +0,051 [0,018 ; 0,093] | 14 / 3 |
| BGE-M3 top 20 | +0,035 [0,006 ; 0,071] | +0,038 [0,004 ; 0,076] | 15 / 4 |

Ces valeurs sont des **résultats observés sur ce jeu de test**, pas une garantie. Les intervalles excluent zéro mais restent larges : le gain est réel sur ces questions, son ampleur est incertaine. La plupart des questions ont le même classement avec les deux rerankers. Les gains se concentrent sur une quinzaine de questions.

Le reranker d'origine apporte déjà l'essentiel du gain sur la liste de l'application : le MRR@10 passe de 0,558 à 0,772, car la fusion RRF seule classe mal. L'adaptation ajoute environ 5 points. Sur la liste BGE-M3, le reranker d'origine dégrade légèrement le Recall@5 (0,827 → 0,807), alors que le reranker adapté le relève à 0,842.

**Latence.** Le reclassement d'une liste prend environ 2,7 s en médiane pour la liste de l'application et 3,8 s pour 20 candidats, sur le processeur Intel Core 5 120U, sans GPU. Les deux modèles ont la même architecture et une latence identique.

## L2.3 — Jeu de données d'adaptation

| Élément | Valeur |
|---|---|
| Questions | 436, dont 10 écartées car leurs passages pertinents chevauchent deux partitions |
| Triplets (question, passage pertinent, négatif difficile) | **1 278** : 858 en entraînement, 114 en validation, 306 en test |
| Négatifs par question | 3 |
| Types des passages pertinents | 1 071 textes, 108 tableaux, 99 descriptions de figures |
| Fichiers | [questions.jsonl](../data/reranker/questions.jsonl), [questions_annotated.jsonl](../data/reranker/questions_annotated.jsonl), [train](../data/reranker/train.jsonl), [val](../data/reranker/val.jsonl), [test](../data/reranker/test.jsonl), [stats.json](../data/reranker/stats.json) |

**Construction.** Les questions ont été rédigées, avec l'aide d'un assistant IA, à partir des 169 passages indexés ([corpus.jsonl](../data/reranker/corpus.jsonl), exporté de PostgreSQL). Elles couvrent les procédures, les caractéristiques techniques, les alarmes, le dépannage, les réglages du panneau, les références de pièces, le carnet d'entretien et les figures. Chaque question porte la liste de ses passages pertinents et une **preuve** : un extrait exact du manuel qui répond à la question.

**Contrôles automatiques** ([build_dataset.py](../src/finetune/build_dataset.py)) :

- la preuve doit figurer dans au moins un passage pertinent. Les 436 annotations passent ce contrôle ;
- les négatifs difficiles sont les passages les mieux classés par BGE-M3 qui ne contiennent pas la preuve, ne partagent pas la page d'un passage pertinent et ne sont pas des doublons textuels. Cela limite les faux négatifs ;
- les négatifs d'entraînement proviennent uniquement des pages d'entraînement.

**Séparation.** Le corpus ne contient qu'un manuel réel. La séparation par famille d'équipements demandée par la feuille de route n'est donc pas possible. Les partitions sont séparées **par pages** : aucune page pertinente d'une question de test n'est pertinente pour une question d'entraînement ou de validation. Le test regroupe les p. 11, 12, 17, 20, 21, 27, 33, 34, 41, 44, 50 et 58, plus le document Orion entier comme document inédit. La validation regroupe les p. 7, 13, 25, 38, 47 et 51. Les tests de [test_finetune.py](../tests/test_finetune.py) vérifient ces propriétés.

## L2.4 — Reranker adapté et versionné

| Élément | Valeur |
|---|---|
| Modèle de base | [cross-encoder/mmarco-mMiniLMv2-L12-H384-v1](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1), révision `1427fd6` |
| Modèle adapté | `maintidoc-reranker-v1`, poids sous `.runtime/models/maintidoc-reranker-v1` (470 Mo, hors Git) |
| Fiche versionnée | [maintidoc-reranker-v1.json](../models/reranker/maintidoc-reranker-v1.json) : empreintes SHA-256 des poids et des données, hyperparamètres, historique, [journal](../models/reranker/maintidoc-reranker-v1.train.log) |
| Perte | RankNet par paire : `softplus(score_négatif − score_pertinent)` |
| Paramètres entraînés | 10,8 M sur 117,6 M : les 6 couches hautes et la tête. Les embeddings et les 6 couches basses sont gelés. |
| Réglages | 2 époques, 8 triplets par pas, lr 2e-5, AdamW (décroissance 0,01), 10 % d'échauffement, longueur maximale 256, graine 42, CPU |
| Choix de l'époque | Meilleur MRR@10 de validation : **époque 1** |
| Durée | 60 min sur CPU |

Le gel des couches basses répond à deux contraintes. Sur CPU, la matrice d'embeddings (250 000 tokens) dominait le coût de l'optimiseur : environ 23 s par pas. Et avec un millier de triplets, il limite le surapprentissage. Ce risque a bien été observé :

| Époque | Perte d'entraînement | MRR@10 validation | nDCG@5 validation |
|---|---:|---:|---:|
| 0 (modèle d'origine) | — | 0,674 | 0,646 |
| 1 (retenue) | 0,355 | **0,688** | 0,661 |
| 2 | 0,183 | 0,673 | 0,669 |

La perte continue de baisser à l'époque 2 alors que le MRR de validation redescend. L'époque 1 est donc conservée.

**Utilisation dans l'application.** [multimodal.py](../src/retrieval/multimodal.py) charge le reranker adapté s'il est présent et revient sinon au modèle d'origine. Le panneau « Classement documentaire » affiche le nom du modèle utilisé. Pour forcer le modèle d'origine, par exemple pour une démonstration comparative :

```powershell
$env:MAINTIDOC_RERANKER = "origine"
```

## L2.5 — Protocole d'évaluation

[evaluate.py](../src/finetune/evaluate.py) mesure trois configurations sur deux jeux de candidats :

- **liste de l'application** : reproduction de la recherche réelle (texte top 4, tableaux top 3, descriptions d'images top 3, seuil 0,40, CLIP top 5, fusion RRF k = 60) ;
- **BGE-M3 top 20** : les 20 passages les plus proches, tous types confondus. Ce jeu isole l'effet du reranker sur une liste plus longue.

Le passage présenté au reranker est le même que dans l'application : les 1 200 premiers caractères. La pertinence est binaire et correspond aux passages annotés. Le nDCG@5 est normalisé par le classement idéal des passages pertinents. Le détail par question et les trois premiers résultats de chaque configuration sont enregistrés dans [reranker_eval.json](reranker_eval.json).

## Limites

- **Un seul manuel réel.** Le test mesure une généralisation à des pages inédites du même manuel, pas à d'autres équipements. Le document Orion, inédit, ne compte que 7 questions. L'élargissement du corpus à 30–50 documents et deux familles reste à faire. Il permettra la séparation par famille et le négatif « voyant similaire d'un autre équipement ».
- **Annotation.** Les questions ont été rédigées avec l'aide d'un assistant IA puis contrôlées automatiquement par leur preuve textuelle. Une relecture humaine d'un échantillon reste recommandée avant de présenter le jeu comme validé par un expert.
- **Questions sur les figures.** Plusieurs vues éclatées ont des descriptions proches, par exemple les séparateurs des p. 43 et 44. Certains négatifs d'images sont donc ambigus.
- **Pertinence binaire et page exclue.** Un passage voisin de même page n'est jamais pris comme négatif. S'il est pertinent sans être annoté, il est compté comme non pertinent dans les métriques, de la même façon pour les trois configurations.
- **Qualité des réponses finales non mesurée.** Cette évaluation porte sur le classement. L'effet sur les réponses générées par le LLM, qui demande plusieurs minutes par question sur CPU, reste à mesurer.
- **Suivi des expériences.** Les métriques et réglages sont enregistrés dans la fiche JSON versionnée. L'enregistrement dans MLflow relève de l'étape 4.

## Reproduire

Depuis la racine, avec PostgreSQL démarré (`docker compose up -d`) et le reranker d'origine téléchargé (voir le README) :

```powershell
.\.venv\Scripts\python.exe -m src.finetune.export_corpus    # passages et embeddings depuis PostgreSQL
.\.venv\Scripts\python.exe -m src.finetune.build_dataset    # contrôles, négatifs difficiles, partitions
.\.venv\Scripts\python.exe -m src.finetune.train_reranker   # environ 1 h sur CPU
.\.venv\Scripts\python.exe -m src.finetune.evaluate         # environ 30 min sur CPU
.\.venv\Scripts\python.exe -m unittest tests.test_finetune tests.test_multimodal -v
```

Le premier lancement de `build_dataset` encode les 436 questions avec BGE-M3, ce qui prend environ 15 min sur CPU. Les embeddings sont ensuite mis en cache sous `.runtime/reranker/`.
