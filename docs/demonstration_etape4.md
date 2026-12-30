# Étape 4 — Démonstration sur Telegram

Captures réalisées le 30 décembre 2026 avec le bot connecté à Telegram, l'API et les modèles exécutés localement sans GPU. Les interventions et les tickets sont fictifs.

| Critère de validation | Preuve |
|---|---|
| Transmettre une photo et recevoir une réponse sourcée | Figures 1 et 2 |
| Poser une question et vérifier la page | Figures 3 et 4 |
| Consulter un historique | Figure 7 |
| Approuver un ticket | Figures 5 et 6 |
| Bloquer une action non autorisée | Figure 7 |

## Photo et réponse sourcée

| Figure 1 — Réponse à la photo | Figure 2 — Page 23 ouverte |
|---|---|
| <img src="images/07-telegram-photo.jpg" width="300" alt="Le bot décrit le panneau et propose les pages 23, 6 et 22"> | <img src="images/08-telegram-page-23.jpg" width="300" alt="Page 23 du manuel avec le même panneau de commande"> |

Le bot décrit le panneau, puis propose trois pages comme pistes. La page 23, en première position, contient bien ce panneau. La photo envoyée est la figure du manuel : ce cas est plus facile qu'une photo prise dans un atelier. La réponse est arrivée en 2 minutes environ.

## Question documentaire

| Figure 3 — Réponse sur la vidange | Figure 4 — Page 16 ouverte |
|---|---|
| <img src="images/09-telegram-vidange.jpg" width="300" alt="Étapes de vidange avec la source page 16"> | <img src="images/10-telegram-page-16.jpg" width="300" alt="Page 16 du manuel, section 7.04 Vidange de l'huile"> |

La source est correcte et les étapes affichées suivent le manuel. **La réponse est toutefois incomplète.** Elle omet la fin de la procédure : verser l'huile lentement, atteindre le niveau MAX sans le dépasser et refermer le bouchon de remplissage. Cet exemple montre pourquoi le technicien doit ouvrir la page citée.

## Abstention, brouillon et ticket

| Figure 5 — Abstention puis brouillon | Figure 6 — Approbation et ticket créé |
|---|---|
| <img src="images/11-telegram-abstention-brouillon.jpg" width="300" alt="Le bot s'abstient sur le variateur Siemens puis affiche un brouillon"> | <img src="images/12-telegram-ticket.jpg" width="300" alt="Après la commande approve, le ticket apparaît dans la liste"> |

Le manuel ne parle pas de variateur Siemens : le bot s'abstient et nomme les termes absents. Il affiche ensuite un brouillon, signale les trois tickets déjà ouverts et ne crée le ticket qu'après `/approve`.

## Droits et clarification

| Figure 7 — Historique et accès refusé | Figure 8 — Compte associé |
|---|---|
| <img src="images/13-telegram-acces-refuse.jpg" width="300" alt="Historique de PACIFIC-01 affiché et accès à PACIFIC-02 refusé"> | <img src="images/14-telegram-association.jpg" width="300" alt="Association du compte à technicien-demo et liste des documents"> |

L'historique de PACIFIC-01 est affiché ; celui de PACIFIC-02 est refusé. Le code d'association visible sur la figure 8 a déjà servi et ne fonctionne plus.

<img src="images/15-telegram-clarification.jpg" width="300" alt="Le bot demande une vue détaillée ou la référence du modèle">

*Figure 9 — Première version du parcours photo : le bot demande une précision au lieu de répondre.* Le modèle de vision avait reconnu l'écran et les boutons, mais n'avait pas rempli la description. La consigne a été corrigée ; la figure 1 montre le résultat obtenu ensuite avec la même photo.
