# MAINTiDOC

Assistant documentaire de maintenance : recherche dans un manuel, réponses sourcées et recherche d’images. L’étape 3 ajoute un service MCP local simulé, un workflow LangGraph et des tickets soumis à validation humaine.

- [Note technique de la partie I et captures](docs/note_technique.md)
- [Étape 3 : architecture, installation, tests et scénario de démonstration](docs/etape3.md)

## Lancer avec l’environnement existant

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-stage3.txt
.\.venv\Scripts\python.exe -m streamlit run src/app/app.py --server.address=127.0.0.1 --server.port=8502
```

Après installation des nouvelles dépendances, redémarrer le processus Streamlit s’il était déjà ouvert. Sélectionner **Interventions et tickets** pour l’étape 3. Le serveur MCP stdio démarre automatiquement à la demande. Ce parcours fonctionne sans charger Ollama ni l’index documentaire ; joindre une réponse documentaire suppose d’avoir utilisé l’assistant de la partie I auparavant.

Ce guide utilise l’environnement du projet déjà configuré. Le fichier historique [requirements.txt](requirements.txt) ne décrit pas encore toutes les dépendances du RAG et ne suffit pas à reproduire l’application entière sur une machine vierge.

## Tests de l’étape 3

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_stage3.py -v
```

Les tests lancent de vrais échanges MCP avec un serveur local et utilisent des bases temporaires. Aucun ticket de l’interface n’est modifié. Les données et secrets locaux sous `.runtime/` sont exclus de Git.

Les tickets et interventions sont des données de démonstration. Le système ne pilote aucun équipement et ne remplace pas un technicien habilité.
