# Alertes logement abordable

Recevoir un e-mail lorsqu’une nouvelle annonce correspondant aux critères apparaît sur [le portail Action Logement](https://logement-actionlogement.fr/). Le programme tourne sur les serveurs GitHub, même lorsque l’ordinateur est éteint. Après activation, une vérification est programmée environ toutes les 5 minutes.

## 1. Créer un compte GitHub et faire une copie

1. Ouvrir [github.com/signup](https://github.com/signup) et créer un compte.
2. Ouvrir le [dépôt du programme](https://github.com/hovjyc/action-logement-scraper).
3. Cliquer sur **Fork**, choisir son compte dans **Owner**, puis cliquer sur **Create fork**.
4. Continuer dans cette copie personnelle du dépôt.

![Repérer le bouton Fork](docs/images/01-fork.png)

## 2. Créer un compte Resend et une clé

1. Créer un compte sur [resend.com/signup](https://resend.com/signup), avec l’adresse qui recevra les alertes.
2. Ouvrir [API Keys](https://resend.com/api-keys), puis cliquer sur **Create API Key**.
3. Dans **Name**, saisir `ActionLogement`. Dans **Permission**, choisir **Sending access**.
4. Créer la clé et la copier. Elle commence par `re_`. La garder secrète.

![Repérer la création de clé Resend](docs/images/02-resend.png)

Avec l’expéditeur par défaut, Resend envoie les alertes à l’adresse de son compte. Aucun domaine supplémentaire n’est nécessaire.

## 3. Ajouter les deux secrets GitHub

Dans la copie personnelle du dépôt : **Settings** → **Secrets and variables** → **Actions** → onglet **Secrets** → **New repository secret**.

Créer ces deux secrets, chacun avec **Name**, **Secret**, puis **Add secret** :

| Name | Valeur à renseigner |
| --- | --- |
| `RESEND_API_KEY` | La clé copiée dans Resend (`re_…`) |
| `EMAIL_TO` | L’adresse e-mail du compte Resend |

![Ouvrir les réglages GitHub](docs/images/03-acces-reglages.png)

## 4. Régler les filtres

Dans **Settings** → **Secrets and variables** → **Actions** → onglet **Variables**, cliquer sur **New repository variable**. Pour chaque filtre, saisir **Name** et **Value**, puis cliquer sur **Add variable**. Les filtres laissés vides gardent leur valeur par défaut : aucun plafond, minimum ou maximum.

| Name | Exemple de Value | Effet |
| --- | --- | --- |
| `FILTER_MAX_RENT` | `600` | Loyer affiché au maximum de 600 € ; `0` = pas de plafond |
| `FILTER_DEPARTMENTS` | `75,92` | Paris et Hauts-de-Seine ; codes séparés par des virgules |
| `FILTER_MIN_ROOMS` | `2` | Au moins 2 pièces ; `0` = aucune limite minimale |
| `FILTER_MAX_ROOMS` | `3` | Au plus 3 pièces ; `0` = aucune limite maximale |
| `FILTER_MIN_SURFACE` | `20` | Au moins 20 m² ; `0` = aucune surface minimale |
| `FILTER_TYPOLOGIES` | `T1,T2` | Types autorisés, séparés par des virgules ; valeurs : `T1`, `T1BIS`, `T2`, `T3`, `T4`, `T5` |

Départements disponibles : `75` Paris, `77` Seine-et-Marne, `78` Yvelines, `91` Essonne, `92` Hauts-de-Seine, `93` Seine-Saint-Denis, `94` Val-de-Marne, `95` Val-d’Oise. Laisser `FILTER_DEPARTMENTS` vide pour ne pas limiter par département. Laisser `FILTER_TYPOLOGIES` vide pour accepter tous les types.

Le programme récupère toutes les annonces de logement abordable dans un rayon de 100 km autour de Paris. Les filtres sont appliqués localement pour décider quelles annonces déclenchent un e-mail. Modifier un filtre ne change pas l'état de disponibilité des annonces déjà suivies et ne déclenche pas d'alerte à lui seul.

Exemple : renseigner `600` pour `FILTER_MAX_RENT`, `75,77,78,91,92,93,94,95` pour `FILTER_DEPARTMENTS`, et laisser les autres valeurs vides pour accepter toute taille et tout type.

![Exemple de réglage d’un filtre](docs/images/05-variables.png)

## 5. Activer les Actions et faire un premier test

1. Dans **Settings** → **Actions** → **General**, autoriser les Actions si GitHub le demande, puis enregistrer.
![Lancer le premier test](docs/images/07-tester.png)
2. Cliquer sur l’onglet **Actions** du dépôt. Si GitHub affiche une demande d’activation, cliquer sur le bouton de confirmation proposé.
3. Dans la liste de gauche, choisir **Surveillance logement abordable**, puis **Run workflow**.
4. Laisser la branche `master` et la case **dry_run** cochée. Cliquer sur **Run workflow**.
5. Ouvrir l’exécution terminée pour voir si des annonces correspondent. Ce test n’envoie pas de mail et ne modifie pas l’historique.
![Lancer le premier test](docs/images/08-action.png)

Après ce test, les vérifications programmées envoient un e-mail lorsqu’une nouvelle annonce ou une annonce de nouveau disponible correspond aux filtres. Une annonce est considérée comme retirée après trois vérifications complètes et réussies successives durant lesquelles elle est absente. Une erreur API, un délai dépassé ou une pagination incomplète laisse son compteur intact. Si elle réapparaît après un retrait confirmé, elle peut déclencher une nouvelle alerte avec la même référence et la même date de publication. Une annonce avec une nouvelle date de publication peut également déclencher une alerte.

Le fichier `seen.json` conserve l'historique et suit la disponibilité de toutes les annonces de la zone, y compris celles hors filtres. L'ancien format est migré automatiquement sans renvoyer les annonces déjà signalées qui sont toujours disponibles. L'état est sauvegardé après chaque vérification réussie, même en l'absence d'e-mail. Le mode `dry_run` ne modifie aucun fichier et n'envoie aucun message.

Le titre d'un commit automatique indique ce qui a changé, par exemple `Annonces : 2 ajouts, 1 retrait, 1 retour`. Un retour est identifié par la référence de l'annonce, même si sa date de publication a changé. Un ajustement des compteurs d'absence peut produire un commit intitulé `Annonces : suivi de disponibilité`.

## 6. Modifier les critères ou arrêter les alertes

Pour changer un critère, revenir dans **Settings** → **Secrets and variables** → **Actions** → **Variables**, modifier la valeur voulue et enregistrer. Le changement s’applique à la prochaine vérification.

Pour arrêter les alertes, ouvrir **Actions** → **Surveillance logement abordable**, cliquer sur **…**, puis **Disable workflow**. Pour les reprendre, revenir au même endroit et cliquer sur **Enable workflow**.
