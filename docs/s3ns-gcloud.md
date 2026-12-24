# gcloud sur S3NS

Mode d'emploi pour utiliser la CLI `gcloud` sur les projets S3NS (load balancer, Cloud Armor, logs).

## Prérequis

- gcloud installé ([installation officielle](https://cloud.google.com/sdk/docs/install)) et une **configuration par environnement** (`s3ns-prod`, `s3ns-staging`), chacune avec l'univers `s3nsapis.fr` : voir « Installation et configurations ».
- Un rôle IAM sur les projets, et un compte invité dans le tenant Entra France Travail.
- La WIF config (JSON dans le _Vaultwarden_), à ranger dans un fichier local : voir « Installation et configurations ».

## Installation et configurations

1. Installer gcloud avec la [procédure officielle](https://cloud.google.com/sdk/docs/install), puis vérifier : `gcloud version`.
2. Créer une configuration par environnement. Une configuration regroupe l'univers, le projet et le compte, ce qui évite de les repasser à chaque commande :

```bash
gcloud config configurations create s3ns-prod
gcloud config set universe_domain s3nsapis.fr
gcloud config set project <id-projet-prod>

gcloud config configurations create s3ns-staging
gcloud config set universe_domain s3nsapis.fr
gcloud config set project <id-projet-staging>
```

Les IDs de projet (de la forme `s3ns:<nom>`) figurent dans l'URL du lien de connexion à la console S3NS. Ils ne sont volontairement pas écrits ici : le repo est public.

`configurations create` active la configuration créée : les `config set` qui suivent s'appliquent donc à elle.

3. Créer le fichier de login WIF (`external_account_authorized_user_login_config`). Son contenu est dans le _Vaultwarden_ ; le coller dans le fichier ouvert par :

```bash
mkdir -p ~/.config/gcloud/s3ns
${EDITOR:-nano} ~/.config/gcloud/s3ns/login-config.json
python3 -m json.tool ~/.config/gcloud/s3ns/login-config.json > /dev/null && echo JSON_OK
```

Le fichier ne contient aucun secret (des endpoints d'authentification), mais il reste hors du repo.

4. Vérifier : `gcloud config configurations list` doit montrer les deux configurations avec `s3nsapis.fr` en `UNIVERSE_DOMAIN` et leur projet.

Changer d'environnement : `gcloud config configurations activate s3ns-prod` (ou `s3ns-staging`).

## Connexion

```bash
gcloud config configurations activate s3ns-prod
gcloud auth login --login-config=$HOME/.config/gcloud/s3ns/login-config.json --no-launch-browser
```

1. Ouvrir l'URL affichée dans le **profil de navigateur lié au compte France Travail**.
2. Coller le code affiché par la page `authcode` dans le terminal.
3. Lancer la commande **dans un vrai terminal** : elle lit une saisie, elle plante sans stdin.

Le login est enregistré par configuration. Pour réutiliser le compte sur l'autre environnement :
`gcloud config set account <principal>` après `gcloud config configurations activate s3ns-staging`.

Vérifier : `gcloud auth list`, puis `gcloud projects describe <projet>`.

## Utiliser

1. **Activer l'environnement** avant toute commande, puis contrôler le contexte (compte, projet, univers) :

```bash
gcloud config configurations activate s3ns-prod   # ou s3ns-staging
gcloud config list
```

2. **Lancer la commande.** Elle s'applique au projet de la configuration active.

Un *backend service* est l'objet du load balancer qui regroupe les serveurs derrière lui et porte ses réglages : journalisation des requêtes, politique Cloud Armor. Pour connaître son nom et sa région :

```bash
gcloud compute backend-services list --format="table(name,region.basename())"
```

Sortie (noms d'exemple) :

```
NAME                     REGION
backend-lb-<appli>-prod  <region>
```

Puis, pour lire ses réglages de journalisation et la politique de sécurité attachée :

```bash
gcloud compute backend-services describe backend-lb-<appli>-prod \
  --region=<region> \
  --format="yaml(logConfig,securityPolicy)"
```

- `describe <nom>` affiche un objet précis ; `--region` est obligatoire car ce backend est régional.
- `--format="yaml(logConfig,securityPolicy)"` ne garde que ces deux champs, au lieu de tout l'objet.

3. **Cibler un autre environnement le temps d'une commande**, sans changer de configuration active. Les noms diffèrent sur staging : refaire d'abord le `list` avec la même option.

```bash
gcloud compute backend-services list --configuration=s3ns-staging \
  --format="table(name,region.basename())"
```

Options utiles, valables sur la plupart des commandes :

| Option | Effet |
|---|---|
| `--configuration=<nom>` | utilise cette configuration pour la commande seulement |
| `--project=<id>` | remplace le projet de la configuration |
| `--format=<yaml\|json\|value(champ)>` | choisit la sortie ; `value(...)` se prête aux pipes (`sort`, `wc -l`) |
| `--limit=<n>`, `--freshness=<durée>` | bornent une lecture de logs (`7d`, `1h`) |

Préférer `--configuration` à un `activate` quand on alterne entre prod et staging dans un script : on évite de lancer une commande sur le mauvais environnement.

## Lire l'effet d'un rate limit Cloud Armor

Chaque requête loguée par le load balancer porte le verdict du rate limit : `RATE_LIMIT_THRESHOLD_CONFORM` (sous le seuil), `RATE_LIMIT_THRESHOLD_EXCEED` (au-dessus) ou `BAN_THRESHOLD_EXCEED` (règle `rate_based_ban`). En preview la requête est servie dans tous les cas ; règle active, elle est refusée (`outcome=DENY`). Les champs sont documentés [ici](https://docs.cloud.google.com/armor/docs/request-logging).

Se placer sur la configuration de l'environnement (`gcloud config configurations activate s3ns-prod`), puis :

```bash
FILTRE_LB='resource.type="http_external_regional_lb_rule"'
POLICY='jsonPayload.enforcedSecurityPolicy'   # règle en preview : jsonPayload.previewSecurityPolicy
DEPASSE="$POLICY.rateLimitAction.outcome:(\"RATE_LIMIT_THRESHOLD_EXCEED\" OR \"BAN_THRESHOLD_EXCEED\")"

# Y a-t-il eu des dépassements ? Aucune sortie = aucun dépassement sur la période.
gcloud logging read "$FILTRE_LB AND $DEPASSE" --freshness=7d --limit=100 \
  --format="value(timestamp,$POLICY.rateLimitAction.key,httpRequest.status,httpRequest.requestUrl)"

# Quelles IP ont dépassé, et combien de fois ?
gcloud logging read "$FILTRE_LB AND $DEPASSE" --freshness=7d --limit=1000 \
  --format="value($POLICY.rateLimitAction.key)" | sort | uniq -c | sort -rn | head
```

- Contrôle du filtre : `$POLICY.name:*` doit renvoyer des lignes. Sinon, le préfixe est faux.
- `--limit` plafonne les lignes lues : un résultat égal au `--limit` est tronqué.
- Ne pas filtrer sur `severity=ERROR` : une requête limitée est loguée normalement. Les `ERROR` du LB sans `status` sont des connexions coupées.
- Le code HTTP d'une requête refusée dépend de l'action de la règle : le lire dans `httpRequest.status`.
- Le taux d'échantillonnage se relit avec
  `gcloud compute backend-services describe <backend> --region=<region> --format="yaml(logConfig)"`.
  Un `sampleRate` < 1 fait manquer une partie des dépassements.
