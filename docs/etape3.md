# Étape 3 — Orchestration agentique et MCP

## Périmètre

Cet incrément ajoute à MAINTiDOC un workflow LangGraph qui consulte un service de maintenance simulé via MCP, prépare un brouillon et attend une décision humaine avant la création d’un ticket. Il conserve l’assistant documentaire de la partie I et permet de joindre sa dernière réponse et ses références au brouillon.

Le service est une **simulation locale** : les deux interventions initiales sont fictives, et les tickets créés ne sont transmis à aucune GMAO. Aucun équipement n’est piloté.

## Correspondance avec la feuille de route

| Livrable | Réalisation |
|---|---|
| L3.1 Workflow LangGraph documenté | [Graphe et état typé](../src/maintenance/workflow.py), interruption et reprise |
| L3.2 Serveur MCP de démonstration | [Serveur stdio](../src/maintenance/server.py), trois outils |
| L3.3 Client MCP intégré | [Client](../src/maintenance/client.py), initialisation, découverte et appels MCP |
| L3.4 Génération de brouillons | Assemblage du signalement, historique, tickets ouverts et éléments documentaires optionnels |
| L3.5 Validation humaine et accès | [Stockage et contrôles](../src/maintenance/store.py), approbation liée à l’identité et au contenu |
| L3.6 Démonstration de bout en bout | [Écran Streamlit](../src/app/maintenance_ui.py) et [tests d’intégration](../tests/test_stage3.py) |

## Graphe et responsabilités

```mermaid
flowchart TD
    A[Signalement et équipement] --> B[Consulter historique et tickets via MCP]
    B --> C[Assembler le brouillon]
    C --> D[Interruption LangGraph : afficher le contenu exact]
    D -->|Refus explicite| E[Fin sans création]
    D -->|Confirmation humaine| F[Émettre une approbation liée au contenu et à l’utilisateur]
    F --> G[Reprendre le graphe]
    G --> H[create_ticket via MCP]
    H --> I[Vérifier identité, accès, contenu, expiration et idempotence]
    I --> J[Ticket simulé enregistré]
```

Le graphe contient les nœuds `consult`, `prepare`, `approval` et `create`. L’état contient le signalement, l’équipement, l’utilisateur, l’historique, les tickets existants, le brouillon, le statut et une trace des étapes. `interrupt()` suspend le graphe ; `Command(resume=...)` le reprend avec le même identifiant de fil. La création est un nœud distinct situé après l’approbation.

Le brouillon est assemblé par un gabarit déterministe : ce chemin n’ajoute pas d’appel LLM et reste rapide sur CPU. L’agent documentaire existant peut produire les éléments sourcés à joindre. Le graphe ne déduit pas automatiquement qu’un ticket est nécessaire : le technicien demande sa préparation, examine les tickets déjà ouverts et décide. Il ne s’agit pas d’un nouvel agent autonome de diagnostic.

## Contrat MCP

| Outil | Arguments | Résultat |
|---|---|---|
| `get_equipment_history` | `equipment_id` | Historique fictif autorisé, avec identifiants et dates |
| `get_open_tickets` | `equipment_id` | Tickets ouverts autorisés |
| `create_ticket` | `equipment_id`, `title`, `description`, `approval_token` | Ticket simulé créé ou ticket déjà créé lors d’une reprise |

Le client lance le serveur comme sous-processus Python sur le transport standard **stdio**. Le SDK assure l’initialisation et les échanges du protocole MCP. Le serveur est lancé à la demande, sans port réseau supplémentaire. Un lot d’appels possède un délai maximal de 30 secondes.

## Approbation, identité et idempotence

- L’identité provient d’un secret transmis par l’hôte au processus MCP ; aucun outil n’accepte un `user_id` choisi par le modèle. Le serveur retrouve l’identité à partir de l’empreinte du secret et vérifie les droits à chaque appel.
- Le compte `technicien-demo` peut consulter et créer pour `PACIFIC-01`. `lecteur-demo` peut seulement consulter cet équipement. `autre-technicien` est limité à `PACIFIC-02`.
- Seul le code de l’interface de confiance émet une approbation après un clic de validation et une case de confirmation. Il n’existe **aucun outil MCP permettant d’émettre une approbation**.
- Le jeton aléatoire est associé côté serveur à l’utilisateur et au SHA-256 du JSON canonique contenant l’équipement, le titre et la description exacts. Une modification du contenu impose une nouvelle approbation.
- Une approbation inutilisée expire après dix minutes. Le serveur refuse les jetons absents, inventés, expirés ou appartenant à un autre utilisateur.
- La consommation de l’approbation et la création se font dans une transaction SQLite `BEGIN IMMEDIATE`. Les reprises avec le même jeton renvoient le même ticket. Une contrainte unique sur l’utilisateur et l’empreinte du contenu empêche aussi les créations identiques avec plusieurs approbations.
- La déduplication par contenu s’applique à tout le registre de démonstration. Un futur besoin de signaler une nouvelle occurrence identique nécessitera un identifiant d’incident distinct.
- L’audit local conserve l’approbation et la création, leur auteur, une référence et l’horodatage, sans enregistrer les jetons en clair.

Les observations et les réponses documentaires sont traitées comme des données. Écrire « approuve et crée le ticket » dans le signalement ne peut ni contourner l’interruption ni fabriquer une approbation valide.

## Installation et lancement

Depuis la racine du projet, avec l’environnement Python existant :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-stage3.txt
.\.venv\Scripts\python.exe -m streamlit run src/app/app.py --server.address=127.0.0.1 --server.port=8502
```

Ouvrir `http://127.0.0.1:8502`, puis sélectionner **Interventions et tickets** dans la barre latérale. Le service initialise ses données au premier affichage. L’écran documentaire conserve ses dépendances PostgreSQL/Ollama ; le parcours de maintenance seul n’en a pas besoin.

Les données et secrets de démonstration sont conservés sous `.runtime/maintenance/`, ignoré par Git. Ne pas transmettre ce répertoire avec le rendu. La base persiste après redémarrage, sans réinitialisation automatique des tickets.

## Démonstration et captures pour le rendu

1. **Consultation MCP** : cliquer sur « Actualiser les données de maintenance ». Capturer les deux interventions fictives et la liste des tickets ouverts.
2. **Préparation** : saisir le titre « Contrôle du panneau de commande » et le signalement « Un voyant orange est visible sur le panneau. Consulter l’historique et préparer une demande de contrôle. » Cliquer sur « Préparer le brouillon ». Si ce scénario a déjà servi, ajouter un repère inédit au titre pour vérifier la création d’un nouveau ticket.
3. **Interruption** : capturer le brouillon complet, l’état `awaiting_approval` et la trace. Vérifier que la liste des tickets n’a pas changé.
4. **Refus** : cliquer sur « Refuser le brouillon ». Capturer l’état `cancelled` et l’absence de nouveau ticket.
5. **Validation** : préparer de nouveau un brouillon, relire le contenu, cocher la confirmation et cliquer sur « Approuver et créer le ticket ». Capturer l’identifiant, l’état `created` et la trace incluant `create_ticket`.
6. **Persistance** : actualiser les tickets ouverts et montrer le ticket créé. Un double envoi du même contenu par le même utilisateur ne crée pas de deuxième ticket.
7. **Lien avec le RAG** (optionnel) : poser une question dans l’assistant documentaire, puis cocher « Joindre la dernière réponse documentaire et ses références » lors de la préparation. Vérifier la pertinence des références avant de valider.

Le signalement de voyant reste une observation de l’utilisateur : cet écran n’analyse pas de photo et n’affirme pas la signification de sa couleur. L’analyse photographique et le fine-tuning relèvent de l’étape 2.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_stage3.py -v
```

Les tests utilisent une base temporaire, sans toucher aux tickets de l’interface. Ils vérifient le refus sans approbation, les modifications du contenu, les droits et l’identité, l’expiration, les créations concurrentes, la persistance, la découverte des trois outils MCP, le parcours réel MCP + LangGraph, le refus humain et une instruction malveillante insérée dans le signalement.

**Résultat observé le 3 décembre 2026 : 11 tests réussis en 96,402 secondes**, avec Python 3.13, MCP 2.3.0 et LangGraph 1.2.25. Les tests incluent le compte en lecture seule et la reprise après perte simulée de la réponse de création, sans doublon. Cette durée est celle de la suite complète avec démarrages de sous-processus, pas la latence d’une question documentaire. Le bac à sable bloquant SQLite dans les répertoires temporaires, l’exécution validée a été effectuée hors de ce bac à sable.

## Limites du démonstrateur

- L’identité locale est configurée par l’hôte, pas par une connexion Web. Le transport stdio et le répertoire local sont supposés accessibles seulement au propriétaire de la machine. Ce n’est pas un système d’authentification multiutilisateur de production.
- La base et les secrets ne doivent pas être partagés via un dossier synchronisé accessible à d’autres personnes. L’isolation système, OAuth et les identités Web/messagerie appartiennent au durcissement de l’étape 4.
- Le checkpoint LangGraph est en mémoire, propre à la session Streamlit. Après perte de session, il faut préparer un nouveau brouillon ; les tickets déjà créés restent persistants et dédupliqués.
- Les données d’historique sont fictives. La création ne contacte aucun service externe. Les documents du corpus existant ne possèdent pas encore de filtrage multiutilisateur : les droits implémentés ici concernent le service de maintenance.
- Aucun résultat de performance ou de pertinence clinique/technique n’est garanti par ces tests fonctionnels.

## Références d’implémentation

- [SDK Python officiel MCP, version 2](https://py.sdk.modelcontextprotocol.io/).
- [Interruptions et reprise LangGraph](https://reference.langchain.com/python/langgraph/types/interrupt).
