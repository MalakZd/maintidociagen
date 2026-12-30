# Guide du technicien : bot Telegram MAINTiDOC

MAINTiDOC cherche dans les manuels et cite les pages utilisées. Il ne pilote aucun équipement, ne garantit aucun diagnostic et ne remplace pas un technicien habilité. **Vérifiez toujours la page citée avant d'intervenir.**

## Première connexion

1. Demandez un code à votre responsable.
2. Dans une conversation privée avec le bot, envoyez `/start VOTRE_CODE`.

Le bot affiche votre identité, votre équipement et les documents que vous pouvez consulter. Le code ne sert qu'une fois. Le bot ne répond pas dans les groupes.

## Commandes

| Commande | Utilisation |
|---|---|
| `/ask Comment vidanger l'huile ?` | Question documentaire. Un message sans commande fonctionne aussi. |
| Photo avec une légende | Analyse d'une photo. La légende contient votre question. |
| `/analyze QUESTION` | Même analyse, en réponse à une photo déjà envoyée |
| `/history` | Historique de votre équipement |
| `/tickets` | Tickets ouverts |
| `/create_ticket Titre \| Signalement` | Prépare un brouillon, sans créer de ticket |
| `/approve` | Crée le ticket avec le contenu affiché |
| `/cancel` | Annule le brouillon |
| `/help` | Rappel des commandes |

## Lire une réponse

- **Sources** : le bouton « Voir p.16 » affiche la page du manuel.
- **Observation de la photo** : description automatique, à vérifier.
- **Incertitudes** : éléments illisibles, ou valeurs que le système n'a pas retrouvées dans les pages citées. Ne les utilisez pas sans vérifier.
- **Question en retour** : aucune source suffisante n'a été trouvée. Précisez la pièce ou envoyez une photo plus nette.

Les réponses peuvent prendre plusieurs minutes. Le bot refuse les demandes de neutralisation d'un dispositif de sécurité.

## Créer un ticket

1. Envoyez `/create_ticket Contrôle du panneau | Un voyant orange est visible depuis ce matin.`
2. Relisez le brouillon entier. Il contient votre signalement, l'historique, les tickets ouverts et votre dernière réponse documentaire si elle date de moins de 30 minutes.
3. Appuyez sur « Approuver et créer » ou « Annuler ».

Pour modifier le contenu, préparez un nouveau brouillon : il remplace le précédent. Un brouillon expire après 30 minutes. Les tickets de cette version sont fictifs et ne partent vers aucun service externe.
