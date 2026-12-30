# Guide d'installation

L'application comprend une API FastAPI, un bot Telegram, une interface Web Streamlit et une base PostgreSQL avec pgvector. Le modèle de langage s'exécute avec Ollama, sur la machine hôte.

## Prérequis

- Docker Desktop, Git et [Ollama](https://ollama.com).
- Python 3.13 pour l'exécution sans Docker.
- Environ 10 Go de disque libres pour les images et les modèles.
- Un compte Telegram pour le bot.

La mémoire est la principale contrainte. BGE-M3, CLIP et le reranker occupent plusieurs gigaoctets, auxquels s'ajoute le modèle Ollama (6,6 Go pour `qwen3.5`). Sur un PC de 16 Go sans GPU, utiliser un modèle plus petit et lancer l'API sans Docker (voir plus bas).

## 1. Récupérer les modèles

```powershell
ollama pull qwen3.5
hf download BAAI/bge-m3
hf download sentence-transformers/clip-ViT-B-32-multilingual-v1
hf download sentence-transformers/clip-ViT-B-32
```

Le téléchargement du reranker est décrit dans le [README](../README.md).

## 2. Créer le bot Telegram

1. Dans Telegram, ouvrir une conversation avec **@BotFather** et envoyer `/newbot`.
2. Choisir un nom, puis copier le jeton fourni.

Ce jeton donne le contrôle du bot. Il ne doit figurer que dans `.env`.

## 3. Configurer les secrets

```powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Compléter `.env` :

| Variable | Valeur |
|---|---|
| `MAINTIDOC_SERVICE_KEY` | Résultat de la commande ci-dessus (32 caractères minimum) |
| `TELEGRAM_BOT_TOKEN` | Jeton de BotFather |
| `MAINTIDOC_DB_PASSWORD` | Mot de passe PostgreSQL. Avec un volume déjà créé, garder l'ancien mot de passe. |
| `HF_CACHE` | Dossier du cache Hugging Face, par exemple `C:/Users/NOM/.cache/huggingface` |

`.env` est exclu de Git et des images Docker.

## 4. Démarrer avec Docker Compose

```powershell
.\scripts\build.ps1
docker compose --profile bot --profile web up -d --no-build
docker compose ps
```

Le script construit les images depuis le dernier commit : **les modifications non commitées ne sont pas incluses**. Il est nécessaire si le projet est dans OneDrive, car Docker refuse alors certains fichiers avec l'erreur « invalid file request ». Ailleurs, `docker compose build` convient aussi.

| Service | Adresse |
|---|---|
| Interface Web (profil `web`) | http://127.0.0.1:8501 |
| API | http://127.0.0.1:8000/health |
| PostgreSQL | 127.0.0.1:5433 |
| Bot (profil `bot`) | Aucun port ouvert : le bot interroge Telegram |

Tous les ports sont limités à la machine locale.

Sur une base vide, il faut indexer les documents depuis l'environnement Python local :

```powershell
$d = "data/extracted/pacific_compresseur_plongee"
.\.venv\Scripts\python.exe src/ingestion/index_text.py "$d/records.json"
.\.venv\Scripts\python.exe src/ingestion/index_images.py "$d/image_descriptions.json"
.\.venv\Scripts\python.exe src/ingestion/index_clip.py "$d/records.json"
.\.venv\Scripts\python.exe src/ingestion/index_text.py data/extracted/demo_upload_atelier_orion/records.json
```

Ne lancer ces commandes qu'une fois : `index_text.py` et `index_images.py` ajoutent les passages sans supprimer les anciens.

## 5. Associer un compte Telegram

L'administrateur crée un code à usage unique, valable 24 heures :

```powershell
docker compose exec api python -m src.api.identity code technicien-demo
```

Le technicien envoie ensuite `/start CODE` au bot. Autres commandes d'administration :

```powershell
docker compose exec api python -m src.api.identity liste
docker compose exec api python -m src.api.identity revoquer telegram:123456
```

| Compte | Équipement | Tickets | Documents |
|---|---|---|---|
| `technicien-demo` | PACIFIC-01 | Consultation et création | Pacific et Orion |
| `lecteur-demo` | PACIFIC-01 | Consultation | Pacific |
| `autre-technicien` | PACIFIC-02 | Consultation et création | Orion |

## Démarrer sans Docker

PostgreSQL reste dans Docker. Le `.env` est lu automatiquement.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
docker compose up -d postgres

# Terminal 1
$env:HF_HUB_OFFLINE = "1"
.\.venv\Scripts\python.exe -m uvicorn src.api.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log

# Terminal 2
.\.venv\Scripts\python.exe -m src.bot.telegram_bot

# Associer un compte
.\.venv\Scripts\python.exe -m src.api.identity code technicien-demo
```

Avec Docker, les identités et les tickets sont dans le volume `appdata`. Sans Docker, ils sont dans `.runtime/`. Ces deux jeux de données sont séparés.

## Réglages

| Variable | Défaut | Rôle |
|---|---|---|
| `MAINTIDOC_LLM` | `qwen3.5:latest` | Modèle des réponses. `qwen2.5:1.5b` convient à un PC sans GPU, avec des réponses moins fiables. |
| `MAINTIDOC_VISION_MODEL` | `qwen3.5:latest` | Modèle d'analyse des photos |
| `MAINTIDOC_LLM_TIMEOUT` | 420 | Délai maximal d'un appel, en secondes. Viser 60 avec un GPU. |
| `MAINTIDOC_LLM_MAX_TOKENS` | 700 | Longueur maximale d'une réponse |
| `MAINTIDOC_QUOTA_PER_HOUR` | 20 | Questions et photos par utilisateur et par heure |
| `MAINTIDOC_RERANKER` | `adapte` | `origine` pour revenir au modèle non adapté |

## Revenir à la version précédente

Le code, les prompts et la configuration sont dans Git. Après `git checkout <commit>`, relancer `.\scripts\build.ps1`, puis `docker compose --profile bot --profile web up -d --no-build`. Les volumes ne sont pas modifiés. Ne pas utiliser `docker compose down -v`, qui supprime l'index, les identités et les tickets.

## Problèmes fréquents

| Symptôme | Solution |
|---|---|
| « invalid file request » à la construction | Utiliser `scripts/build.ps1` |
| « Compte non associé » | Créer un code et envoyer `/start CODE` |
| « Le modèle n'a pas répondu dans le délai prévu » | Choisir un modèle plus petit ou augmenter `MAINTIDOC_LLM_TIMEOUT` |
| « Le modèle local est indisponible » | Démarrer Ollama. Depuis Docker sous Linux, Ollama doit écouter sur l'interface de Docker (`OLLAMA_HOST`). |
| `password authentication failed` | Remettre dans `.env` le mot de passe utilisé à la création du volume |
| Le bot ne répond pas | `docker compose logs bot` ; vérifier le jeton et qu'une seule instance du bot est lancée |
