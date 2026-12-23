# Alerte logement abordable Action Logement (GitHub Actions)

Projet indépendant pour suivre les offres publiques de logement-actionlogement.fr. Aucun compte sur le site n'est nécessaire pour lire les offres. Pas de candidature automatique.

## Installation GitHub

1. Crée un dépôt GitHub vide. Un dépôt public bénéficie généralement des runners standard gratuits ; un dépôt privé peut consommer tes minutes incluses. Ne publie pas de données personnelles.
2. Décompresse ce dossier et importe tous les fichiers, **y compris le dossier caché .github**. Une méthode simple en terminal, dans ce dossier :

    git init
    git add .
    git commit -m "Add affordable housing monitor"
    git branch -M main
    git remote add origin https://github.com/VOTRE_COMPTE/VOTRE_DEPOT.git
    git push -u origin main

3. Crée un compte sur resend.com. Récupère une clé API. En mode test, l'expéditeur onboarding@resend.dev peut nécessiter que le destinataire soit l'adresse du propriétaire du compte Resend ; pour envoyer à d'autres, configure un domaine d'envoi vérifié.
4. Dans GitHub : Settings > Secrets and variables > Actions > Secrets, ajoute RESEND_API_KEY et EMAIL_TO (adresse du destinataire). Sous Variables ajoute les paramètres facultatifs ci-dessous. EMAIL_TO peut aussi être une Variable comme dans le scraper AL'in, mais un Secret est recommandé pour protéger l’adresse du destinataire.
5. Dans Settings > Actions > General, autorise les workflows et vérifie que le workflow peut écrire dans le dépôt (permissions contents:write et politique de branche compatibles). Le fichier seen.json ne contient que les références et dates de publication des annonces déjà notifiées. Ne publie jamais de token.
6. Dans Actions > Surveillance logement abordable > Run workflow, laisse dry_run coché pour le premier essai. Consulte le journal « Vérifier les offres ». Si les offres sont visibles, relance avec dry_run décoché pour vérifier l'envoi de mail.
7. Le workflow planifié est ensuite prévu toutes les 5 minutes. Les exécutions GitHub peuvent être retardées ou omises ; un dépôt public inactif peut voir les workflows programmés désactivés. Vérifie régulièrement les exécutions et notifications d'échec.

## Variables personnalisables (Settings > Secrets and variables > Actions > Variables)

| Nom | Défaut | Signification |
|---|---|---|
| EMAIL_FROM | onboarding@resend.dev | Expéditeur Resend |
| EMAIL_TO | vide | Destinataire (Secret recommandé, priorité sur Variable) |
| FILTER_DEPARTMENTS | 75,77,78,91,92,93,94,95 | Sous-ensemble des 8 départements d’Île-de-France |
| FILTER_MAX_RENT | 600 | Loyer mensuel affiché maximum en euros ; 0 = aucune limite |
| FILTER_MIN_ROOMS | 0 | Nombre minimal de pièces ; 0 = pas de limite |
| FILTER_MAX_ROOMS | 0 | Nombre maximal de pièces ; 0 = pas de limite |
| FILTER_MIN_SURFACE | 0 | Surface minimale en m² ; 0 = pas de limite |
| FILTER_TYPOLOGIES | vide | T1,T1BIS,T2,T3,T4,T5 (T5 inclut les T6 et plus) |

Les noms et conventions sont compatibles avec ceux du projet MtsBsk/ActionLogementScraper, sauf la portée géographique limitée à l’Île-de-France sur ce portail et les deux valeurs par défaut (600 € et les huit départements). Une variable vide rétablit le défaut. Tous les critères renseignés sont cumulatifs. Le nombre de pièces est déduit de la typologie ; T1P / T1' sont interprétés comme T1BIS (une pièce). Un type ou une surface inconnue est exclu quand le critère correspondant est activé. Le logement abordable reste obligatoire.

Exemple : FILTER_DEPARTMENTS=75,92 ; FILTER_MAX_RENT=600 ; FILTER_MIN_SURFACE=20 ; FILTER_TYPOLOGIES=T1,T1BIS,T2.

## Fonctionnement
- Requête POST vers /api/v1/demands/public/offers-overview (endpoint public fourni par l'utilisateur).
- productGuids = 712f4424-7590-4912-8ed8-f192b26557f8 (Patrimoine Pérenne).
- 100 km autour de Paris, puis codes postaux des départements franciliens sélectionnés.
- Loyer affiché <= plafond configuré (600 € par défaut), mensualité, appartement/maison, sans numéro unique obligatoire.
- Pagination de 20 offres, arrêt en cas d'erreur. Un mail regroupant les nouvelles offres par vérification, puis sauvegarde de leurs références.
- Nouvelle annonce = référence + date de publication non déjà signalées (une republication avec nouvelle date est signalée).
- Statistiques : nombre d'offres visibles, publications des sept derniers jours et départements. Les offres retirées avant une vérification sont absentes des résultats.

## Test local
Python 3.12, standard library seulement. Sous Windows, le fuseau Europe/Paris peut nécessiter pip install tzdata.

    python -m unittest -v
    python scraper.py --dry-run

## Validation et limites
La requête directe avec User-Agent descriptif a effectivement répondu HTTP 200 le 23 décembre 2026 à la recherche de 600 € : 19 résultats dans un rayon de 100 km, deux en Île-de-France. Pas de déploiement/test effectué sur les runners GitHub eux-mêmes. Le portail peut refuser l'accès depuis un autre environnement. En cas de 403/429, le script s'arrête sans tenter de contourner le contrôle. Désactiver le workflow en cas de refus répété et vérifier l'autorisation du fournisseur de surveiller les annonces via API avant de relancer. Le rayon ne garantit pas une couverture exhaustive de toutes les communes franciliennes. Le montant affiché ne garantit pas l'absence de charges externes en sus, l'offre est à contrôler. Les journaux du dépôt public affichent des informations d'annonces publiques, jamais les secrets volontairement.
