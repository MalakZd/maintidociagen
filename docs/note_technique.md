# Note technique · Partie I de MAINTiDOC

## 1. Objectif et document

MAINTiDOC aide un technicien à retrouver une procédure, une ligne de dépannage ou un schéma dans un manuel de maintenance. La démonstration repose sur le manuel d'utilisation et d'entretien du compresseur de plongée Nardi Pacific E/P/PG/D/M, révision 2019. Le PDF local comporte 59 pages, et le nom du fichier sans extension, `pacific_compresseur_plongee`, sert d'identifiant de source. Les pages sont numérotées à partir de 1 par l'extracteur.

[Manuel Nardi Pacific, PDF hébergé par Hellopro](https://www.hellopro.fr//documentation/pdf_prod/2/5/3/1719757_da87ba00164013cdcbf22c735c7f7fba_6501352.pdf).

## 2. Architecture

**Indexation.** `extract.py` lit le PDF avec PyMuPDF. Cité dans la feuille de route, PyMuPDF donne un accès direct au texte, aux tableaux détectés et aux images de chaque page. Pour chaque page, `extract` conserve le texte si sa longueur dépasse 100 caractères, convertit les tableaux détectés en Markdown et exporte les images dont les deux dimensions atteignent 150 px. Il produit un `records.json`. Dans `index_text.py`, `build_nodes` découpe le texte avec LlamaIndex (taille 512, recouvrement 64) et conserve chaque tableau dans un nœud. Le pipeline encode ces nœuds avec BGE-M3 puis les enregistre dans `data_maintidoc_text` avec les métadonnées `source`, `page` et `type`. L'énoncé prévoit une analyse du PDF par LlamaIndex, alors que l'analyse est confiée à PyMuPDF.

**Question-réponse.** Le RAG simple récupère cinq passages et transmet à Qwen un contexte numéroté. L'agent LangChain propose trois outils au modèle, pour les textes, les tableaux et les images. Les recherches BGE-M3 filtrent sur le type. La boucle peut interroger le modèle avec outils jusqu'à quatre fois, puis demande une réponse sans outils si cette limite est atteinte. La consigne demande de reprendre la question entière pour chaque recherche et de citer les pages. Streamlit affiche la réponse, les appels d'outils et les pages collectées.

**Images.** Les deux voies sont indépendantes à l'indexation. Le VLM décrit les PNG éligibles d'au moins 10 000 octets. Les descriptions non vides peuvent être indexées avec BGE-M3 sous le type `image`. CLIP encode les images en 512 dimensions et les stocke dans `maintidoc_clip` avec la source, la page et le chemin local. Le modèle texte CLIP multilingue encode la requête, puis PostgreSQL retourne les voisins par distance cosinus. Quand CLIP répond, l'outil de l'agent peut compléter les résultats visuels par des descriptions retrouvées. Une exception CLIP renvoie « Aucune image trouvée. ».

## 3. Modèles et outils

| Rôle | Choix | Remarque |
|---|---|---|
| Extraction | PyMuPDF | Texte, tableaux détectés et images incorporées. |
| Segmentation et index | LlamaIndex et PGVector | Métadonnées en base PostgreSQL et filtrage par type. |
| Embeddings textuels | `BAAI/bge-m3` | Vecteurs de 1 024 dimensions pour les passages et les descriptions. |
| Génération et choix des outils | `qwen3.5:latest` via Ollama | Appels directs dans le RAG simple, intégration LangChain dans l'agent. |
| Description visuelle | `qwen2.5vl:7b` via Ollama | Consigne courte, contrôle heuristique des répétitions et deux tentatives au maximum. |
| Recherche image | `clip-ViT-B-32` et `sentence-transformers/clip-ViT-B-32-multilingual-v1` | Encodeurs image et requête, vecteurs de 512 dimensions. |
| Interface | Streamlit | Questions et upload avec journal de progression. |

## 4. Résultats mesurés

**Index Pacific.** PostgreSQL contient 132 passages (101 textes et 31 tableaux), dont deux passages texte p. 16, et 31 vecteurs CLIP de 512 dimensions. La table texte contient aussi 31 descriptions d'images distinctes de type `image`, indexées avec BGE-M3. Les descriptions ont été rédigées après examen visuel des 31 images. Le contrôle SQL confirme que chaque description enregistrée correspond au fichier JSON. Le calcul des embeddings texte et tableaux a duré 10 min 40 s selon la barre de progression.

**Recherche vectorielle.** Le RAG simple a retrouvé les pages attendues pour quatre questions (vidange p. 16, alarmes p. 29, démarrage p. 30 et filtres p. 18). Une question hors sujet a obtenu des scores de 0,28 à 0,30 et un refus.

**Upload Streamlit.** Pour `demo_upload_atelier_orion.pdf`, le journal annonce trois passages texte indexés et se termine par `PIPELINE TERMINE`. L'agent a donné le code attendu, `ORION-7429` (p. 2).

## 5. Limites observées

- **Extraction.** Le PDF incorpore des images fragmentées et répète les en-têtes dans les passages extraits. La p. 19 donne 100 caractères de texte après nettoyage.
- **Images.** Le premier test sur trois images a signalé des répétitions et des détails inventés. Le code applique maintenant une consigne stricte et un contrôle de dégénérescence. La difficulté de CLIP sur les schémas noir et blanc est signalée dans les premiers tests. Le test CLIP « panneau de commande électronique » a classé les p. 23, 34 et 36 dans cet ordre, avec trois scores affichés à 0,26. La vérification visuelle confirme que la p. 23 montre le panneau. Les p. 34 et 36 montrent des vues éclatées de pièces. Un résultat pertinent sur trois, placé en tête.
- **Réponses.** Les premiers tests signalent des citations concentrées sur `[1]` avant durcissement du prompt. Les lignes d'un tableau de pannes peuvent être associées à tort. Le contrôle de fidélité nécessite une comparaison de chaque détail avec le PDF.
- **Déploiement.** Les sept essais de la première évaluation ont duré de 202 à 585 secondes sur CPU, soit environ 3 à 10 minutes. Les recherches ne filtrent pas par document. L'upload ne décrit pas les images et n'alimente pas CLIP. Il remplace les passages en base pour un nom de source identique avant de lancer l'indexation.

## 6. Exemples de questions et réponses avec verdict

### Première évaluation (index possiblement incomplet, cause non vérifiée)

Les réponses sont résumées à partir des extraits du rapport de la première évaluation.

| Question | Réponse ou comportement consigné | Attendu et verdict provisoire | Temps (s) |
|---|---|---|---:|
| Comment vidanger l'huile du compresseur ? | Refus documentaire, aucune page. | La procédure figure p. 16 du PDF local. Refus (page attendue absente ou non retrouvée). | 441 |
| Pourquoi le compresseur ne démarre-t-il pas ? | Refus documentaire, aucune page. L'agent a appelé la recherche de tableaux. | Le tableau p. 30 contient les couples cause/remède. Refus (page attendue absente ou non retrouvée). | 293 |
| Que faire en cas d'alarme ? | Refus documentaire, aucune page. | Une rubrique dédiée figure p. 29. Refus (page attendue absente ou non retrouvée). | 247 |
| Quand remplacer les cartouches de filtre ? | Refus documentaire, aucune page. | Page attendue dans la première évaluation : p. 18, consacrée au filtre à charbon actif. | 229 |
| Comment choisir Celsius ou Fahrenheit ? | Refus explicite après consultation des p. 11, 14 et 35. | Page attendue dans la première évaluation : p. 27. | 585 |
| Montre-moi le panneau de commande électronique. | L'agent propose les p. 23, 34 et 36. | Pages attendues dans la première évaluation : p. 24 à 28. Les p. 34 et 36 contiennent des listes de pièces. | 202 |
| Quelle est la capitale de la France ? | Refus sans appel d'outil. | Refus attendu et observé. | 445 |

### Évaluation sur l'index restauré

| Question | Interface | Passages retrouvés et scores | Réponse et verdict |
|---|---|---|---|
| Comment vidanger l'huile du compresseur ? | Ligne de commande | p. 14 (0,63), p. 15 (0,67), p. 16 (0,73 et 0,83) | Dix étapes conformes à la section 7.04, avec citation p. 16. Réussi. |
| Comment vidanger l'huile du compresseur ? | Streamlit | p. 14 (0,57), p. 15 (0,60), p. 16 (0,66 et 0,77) | Dix étapes conformes à la section 7.04, avec citation p. 16. Réussi. La requête affichée par `search_text` est tronquée. |
| Le compresseur ne démarre pas, quelles sont les causes et les remèdes ? | Ligne de commande | p. 3 (0,56), p. 30 (0,74), p. 54 (0,54) | L'agent a utilisé la recherche de tableaux et présenté des couples cause/remède en citant la p. 30. Page attendue retrouvée. |
| Que faire en cas d'alarme ? | Ligne de commande | p. 17 (0,54), p. 27 (0,57), p. 29 (0,57 et 0,59) | L'agent a cité la p. 29 pour les alarmes générales et la p. 17 pour le niveau d'huile. Page attendue retrouvée. Durée de 292 s. |
| Comment choisir l'unité de température (Celsius ou Fahrenheit) ? | Ligne de commande | p. 11 (0,46), p. 17 (0,44), p. 24 (0,55), p. 25 (0,50 et 0,58), p. 27 (0,58, deux passages), p. 53 (0,53) | Deux appels à la recherche de texte. La réponse cite la p. 25 pour accéder au menu et la p. 27 pour choisir Celsius ou Fahrenheit. Page attendue retrouvée. Durée de 506 s. |

## 7. Conclusion et suite

L'extraction, les chemins d'indexation, le RAG agentique et l'interface sont implémentés. La Partie I reste partielle en conditions de démonstration. L'index texte et tableaux a été reconstitué et la question de vidange a été validée. Le parcours de question-réponse dans Streamlit est validé pour la vidange. L'upload d'un PDF de trois pages et la réponse fondée sur ce document ont été validés avec le PDF de test Orion. Le test CLIP sur le panneau a trouvé une image pertinente sur trois.
