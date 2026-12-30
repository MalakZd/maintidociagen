# MAINTiDOC

Assistant documentaire de maintenance : recherche dans un manuel, réponses sourcées, analyse de photos, historique via MCP et tickets simulés soumis à validation humaine. Il est accessible depuis une interface Web locale et un bot Telegram.

- [Guide d’installation](docs/guide_installation.md) et [guide du technicien](docs/guide_utilisateur.md)
- [Note technique de la partie I et captures](docs/note_technique.md)
- [Étape 2 : jeu de données, reranker adapté et rapport comparatif nDCG@5 / MRR@10](docs/etape2_finetuning.md)
- [Étape 3 : architecture, installation, tests et scénario de démonstration](docs/etape3.md)
- [Étape 4 : bot, API, sécurité, limites et démonstration](docs/etape4.md)
- [Étape 4 : rapport d’évaluation](docs/evaluation_etape4.md)
- [Étape 4 : démonstration sur Telegram, captures](docs/demonstration_etape4.md)

## Démarrage rapide avec Docker

Compléter d’abord `.env` à partir de `.env.example` (voir le [guide d’installation](docs/guide_installation.md)).

```powershell
.\scripts\build.ps1
docker compose --profile bot --profile web up -d --no-build
docker compose exec api python -m src.api.identity code technicien-demo
```

## Lancer l’interface Web avec l’environnement existant

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run src/app/app.py --server.address=127.0.0.1 --server.port=8502
```

Après installation des nouvelles dépendances, redémarrer le processus Streamlit s’il était déjà ouvert. Sélectionner **Interventions et tickets** pour l’étape 3. Le serveur MCP stdio démarre automatiquement à la demande. Ce parcours fonctionne sans charger Ollama ni l’index documentaire ; joindre une réponse documentaire suppose d’avoir utilisé l’assistant de la partie I auparavant.

## Classement des résultats du parcours photo

Le parcours photo fusionne les listes des passages, des tableaux, des descriptions d’images et de CLIP. Il applique ensuite le [reranker multilingue MiniLM](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1). Le panneau **Classement documentaire** affiche le rang de chaque résultat avant et après reclassement. L’assistant utilise les cinq premiers résultats pour préparer la réponse documentaire.

Pour installer le reranker dans un nouvel environnement du projet, télécharger ses poids publics et son tokenizer une seule fois depuis la racine. Les fichiers occupent environ 493 Mo dans `.runtime`.

```powershell
.\.venv\Scripts\hf.exe download cross-encoder/mmarco-mMiniLMv2-L12-H384-v1 config.json model.safetensors tokenizer.json tokenizer_config.json special_tokens_map.json sentencepiece.bpe.model --revision 1427fd6 --local-dir .runtime/models/mmarco-mMiniLMv2-L12-H384-v1
```

Streamlit charge ce modèle depuis le disque. Tant que les poids sont indisponibles, le panneau indique que le rang provient de la fusion seule.

Le reranker adapté au manuel, `maintidoc-reranker-v1`, est utilisé en priorité quand ses poids sont présents sous `.runtime/models/maintidoc-reranker-v1`. Ses poids ne sont pas dans Git : il faut les régénérer avec `python -m src.finetune.train_reranker`. Sa fiche versionnée se trouve dans [models/reranker](models/reranker). Pour revenir au modèle d'origine, définir `MAINTIDOC_RERANKER=origine`. Le détail des mesures est dans le [rapport de l'étape 2](docs/etape2_finetuning.md).

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

Les tests des étapes 3 et 4 lancent de vrais échanges MCP avec un serveur local et utilisent des bases temporaires. Aucun ticket de l’interface n’est modifié. Les données et secrets locaux sous `.runtime/` sont exclus de Git.

Les tickets et interventions sont des données de démonstration. Le système ne pilote aucun équipement et ne remplace pas un technicien habilité.
