# heartbeat

App Scalingo dédiée à **Heartbeat** (Elastic), déployée via le buildpack
[`SocialGouv/heartbeat-buildpack`](https://github.com/SocialGouv/heartbeat-buildpack).
Effectue des pings HTTP périodiques (`@every 5s`) sur les endpoints des apps
Pass Emploi pour détecter les indisponibilités (uptime), et écrit directement
dans Elasticsearch — **hors** Logstash, contrairement aux logs applicatifs.

> **Rétention des données dans Elasticsearch** (`heartbeat-*`, 90 j) :
> [`elasticsearch/metriques/README.md`](../elasticsearch/metriques/README.md).
> Ce README-ci documente **quoi** est supervisé (endpoints, config du binaire) ;
> l'autre documente **combien de temps** la donnée est gardée (policy ILM).

## Fonctionnement

`start.sh` génère `heartbeat.yml` à partir de `heartbeat.template.yml` par
substitution des variables d'environnement (`envsubst`), puis lance le binaire
`heartbeat` en mode `-e` (logs sur stderr, pas de fichier).

Monitors définis dans `heartbeat.template.yml` :

| Monitor                  | Type | Fréquence  | Condition de succès |
|---------------------------|------|------------|----------------------|
| `$API_SERVICE_NAME`       | http | `@every 5s`  | status `200`         |
| `$FRONT_SERVICE_NAME`     | http | `@every 5s`  | status `200`         |
| `$AUTH_SERVICE_NAME`      | http | `@every 5s`  | status `200`         |
| Wordpress (doc, 3 pages)  | http | `@every 60s` | status `200`         |

## Variables d'environnement requises

| Variable                 | Description                                              |
|---------------------------|-----------------------------------------------------------|
| `ELASTICSEARCH_HOST`      | Hôte Elasticsearch (Elastic Cloud)                         |
| `ELASTICSEARCH_API_KEY`   | Clé API d'écriture, au format `id:api_key` (cf. « Clé API ») |
| `ELASTIC_BEAT_TOOLS`      | `heartbeat` : le ou les Beats installés par le buildpack  |
| `ELASTIC_BEAT_VERSION`    | Version de Heartbeat, lue à la construction (cf. « Monter de version ») |
| `API_SERVICE_NAME`        | Nom logique du service API (identifiant + libellé monitor)|
| `API_URL`                 | URL à surveiller pour l'API                                |
| `FRONT_SERVICE_NAME`      | Nom logique du service front                               |
| `FRONT_URL`                | URL à surveiller pour le front                             |
| `AUTH_SERVICE_NAME`        | Nom logique du service d'authentification                 |
| `AUTH_URL`                 | URL à surveiller pour l'auth                               |
| `WORDPRESS_ENABLED`        | `true`/`false` — active le monitor de la doc Wordpress     |

## Déploiement Scalingo

- **Process** : type **`web`** (`Procfile`) — expose un port HTTP (nginx,
  `.buildpacks`) requis par Scalingo pour valider le déploiement.
- **Buildpacks** (dans l'ordre) : `apt-buildpack` (installe `gettext-base` pour
  `envsubst`, cf. `Aptfile`) → [`elastic-beats-buildpack`](https://github.com/France-Travail/elastic-beats-buildpack), figé sur un tag dans `.buildpacks`,
  (installe Heartbeat depuis l'archive officielle d'Elastic, lanceur `./bin/heartbeat`)
  → `nginx-buildpack`.

## Clé API

Heartbeat écrit avec sa propre clé, limitée à `heartbeat-*` : écriture des
documents, et lecture pour retrouver au démarrage le dernier état de chaque
moniteur (sans elle, 403 et état perdu à chaque redémarrage). Elle ne gère ni
template ni ILM (`setup.*.enabled: false`). Bitwarden : « API Key Elastic pour
Heartbeat - Prod ». À créer dans Kibana → Dev Tools :

```
POST /_security/api_key
{
  "name": "heartbeat-prod",
  "role_descriptors": {
    "heartbeat_ecriture": {
      "cluster": ["monitor"],
      "indices": [{ "names": ["heartbeat-*"], "privileges": ["create_doc", "auto_configure", "read"] }]
    }
  },
  "metadata": { "app": "pass-emploi-heartbeat-prod" }
}
```

`ELASTICSEARCH_API_KEY` vaut `<id>:<api_key>` de la réponse, pas la valeur
`encoded` (refusée par Heartbeat). Une clé refusée ou révoquée se voit dans les
logs de l'app (« events were dropped ») et déclenche l'alerte M15.

La clé appartient au compte qui l'a créée et apparaît sous son nom dans la liste
des clés API. Au départ d'une personne, ne pas invalider ses clés en bloc :
créer d'abord la remplaçante, la poser dans `ELASTICSEARCH_API_KEY` et
redémarrer l'app, puis invalider l'ancienne.

## Monter de version

La version est celle de `ELASTIC_BEAT_VERSION` : la changer ne demande pas de
commit, seulement un redéploiement. Heartbeat écrit dans le data stream
`heartbeat-<version>`.
Heartbeat ne crée pas son template : il faut le créer **avant** de déployer la
nouvelle version. Sinon, Elasticsearch crée à sa place un index ordinaire
`heartbeat-<version>` aux types de champs devinés (`text` au lieu de `keyword`),
qui fait échouer les requêtes sur `heartbeat-*`, alertes de disponibilité
comprises ; il faut alors créer le template, supprimer cet index
(`DELETE /heartbeat-<version>`) et laisser le relevé suivant créer le data stream.

1. Créer dans Dev Tools une clé temporaire :
   ```
   POST /_security/api_key
   {
     "name": "heartbeat-setup-temporaire",
     "expiration": "1h",
     "role_descriptors": {
       "heartbeat_setup": {
         "cluster": ["monitor", "manage_index_templates", "manage_ilm"],
         "indices": [{ "names": ["heartbeat-*"], "privileges": ["manage"] }]
       }
     }
   }
   ```
2. Créer le template avec le binaire de la **nouvelle** version, téléchargé et
   vérifié dans un conteneur ponctuel (la clé, `<id>:<api_key>`, saisie sans
   affichage ; `V` est la nouvelle version) :
   ```
   read -rs K && scalingo --region osc-secnum-fr1 --app pass-emploi-heartbeat-prod run -e "SETUP_API_KEY=$K" -e "V=<version>" -- bash -c 'set -e; a=heartbeat-$V-linux-x86_64; u=https://artifacts.elastic.co/downloads/beats/heartbeat/$a.tar.gz; cd /tmp && curl -fsSLO $u && curl -fsSLO $u.sha512 && sha512sum -c $a.tar.gz.sha512 && tar -xzf $a.tar.gz && cd /app && envsubst < heartbeat.template.yml > /tmp/heartbeat.yml && /tmp/$a/heartbeat setup --index-management -c /tmp/heartbeat.yml --path.home /tmp/$a --path.data /tmp/heartbeat-data -E setup.template.enabled=true -E setup.ilm.enabled=true -E output.elasticsearch.api_key="$SETUP_API_KEY"'; unset K
   ```
   Réponse attendue : `Index setup finished.` ; `GET /_index_template/heartbeat-<version>` répond.
3. Invalider la clé temporaire : `DELETE /_security/api_key` avec `{"name": "heartbeat-setup-temporaire"}`.
4. Changer la version et redéployer :
   ```
   scalingo --region osc-secnum-fr1 --app pass-emploi-heartbeat-prod env-set ELASTIC_BEAT_VERSION=<version>
   scalingo --region osc-secnum-fr1 --app pass-emploi-heartbeat-prod integration-link-manual-deploy master
   ```
5. Vérifier : `GET /_data_stream/heartbeat-<version>` existe, et les relevés y arrivent.
