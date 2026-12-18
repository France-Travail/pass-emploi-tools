# Intégrations Fleet de l'agent dédié

Ce que supervise l'Elastic Agent dédié (`pass-emploi-elastic-agent-<env>`) :
intégrations Fleet, requêtes du package SQL, programmes CEL et leurs tests.
L'app Scalingo elle-même (déploiement, variables, `start.sh`) est décrite dans
[`elastic-agent/README.md`](../../elastic-agent/README.md).

## Architecture

```
pass-emploi-elastic-agent-perf   ← cette app (1 seule instance)
  └── Elastic Agent Fleet
        ├── Intégration Redis → Redis Logstash (redis-logstash-<env>)
        ├── Intégration Redis → Redis de l'api (redis-api-prod : info, keyspace, key sur les files Bull)
        ├── Intégration Redis → Redis de connect (redis-connect-prod : info, keyspace)
        ├── Intégration PostgreSQL → base de l'api (postgresql-api-prod : database, bgwriter)
        ├── SQL Input ×8 → statistiques des requêtes, des index, des tables, sessions, verrous et droits du lecteur de la base de l'api
        ├── Intégration Custom API (CEL) → API Scalingo /stats (mémoire des conteneurs)
        └── Intégration Custom API (CEL) → API des bases Scalingo /metrics (instances des bases)
```

## Générer, pousser, vérifier

Les intégrations des bases (Redis, PostgreSQL, SQL Input, métriques des
instances) sont **générées** : ne pas les modifier dans Fleet, sinon la
prochaine poussée écrase la modification et « verifier » la signale.

| Je veux…                                                                                    | Je fais…                                                                                                                                       |
|---------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------|
| superviser une base de plus                                                                 | une entrée dans [`bases.json`](bases.json) (`postgresql`, `redis`, ou `redis-bull` pour un Redis avec les files Bull), puis générer et pousser |
| changer une requête SQL, un programme CEL, un réglage                                       | le fichier dans `integrations/`, [`requetes-sql.json`](requetes-sql.json) ou `modeles/`, puis générer et pousser                               |
| réparer la collecte Redis après un mot de passe changé par Scalingo                         | pousser, sans rien modifier                                                                                                                    |
| réparer la collecte PostgreSQL après un changement du mot de passe de `supervision_elastic` | pousser, avec `SUPERVISION_PG_MOT_DE_PASSE`                                                                                                    |
| savoir si Fleet a divergé du repo                                                           | vérifier                                                                                                                                       |

```bash
cd kibana/agents
python3 -I generer-integrations.py                      # génère generated/<env>/, sans réseau ni secret
python3 -I generer-integrations.py pousser --env perf   # FLEET_SCALINGO_API_TOKEN, SUPERVISION_PG_MOT_DE_PASSE, KIBANA_URL, ES_API_KEY (écriture Fleet)
python3 -I generer-integrations.py verifier --env prod  # KIBANA_URL, ES_API_KEY (lecture)
```

- **Générer** écrit un fichier par intégration dans `generated/<env>/`, à
  commiter ; les repères `@@…@@` (hôtes, mots de passe, identifiants d'addon,
  quotas des plans, date de l'autorité) y restent.
- **Pousser** lit dans Scalingo l'hôte, le port et le nom de la base PostgreSQL
  (`SCALINGO_POSTGRESQL_URL` de l'app), l'hôte, le port et le mot de passe de
  chaque Redis (`SCALINGO_REDIS_URL`), son addon, son plan, son réglage
  *Force TLS* et la date de l'autorité de certification, remplit les repères à
  la volée et crée ou met à jour chaque intégration par son nom. La base
  PostgreSQL est lue avec le rôle en lecture seule `supervision_elastic`,
  jamais avec l'utilisateur de l'app : son mot de passe n'est pas dans
  Scalingo, il vient de `SUPERVISION_PG_MOT_DE_PASSE`. Les mots de passe vont
  dans les secrets Fleet ; rien de secret n'est écrit ni affiché. Une base
  illisible dans Scalingo est signalée et sautée, les autres sont poussées.
  **Rien n'est jamais supprimé.**
- **Vérifier** compare Fleet aux fichiers générés, policy de rattachement
  comprise, et liste, sans échouer, les intégrations de la policy que le script
  ne gère pas (stack d'observabilité : Redis de Logstash, mémoire des
  conteneurs, System). Limite : les valeurs remplies à la poussée (hôtes,
  bloc *SSL*, identifiants d'addon, quotas) ne sont pas contrôlées, `verifier`
  ne lisant pas Scalingo ; seule leur présence l'est.

Clés :

- `FLEET_SCALINGO_API_TOKEN` : le jeton `fleet-supervision` du compte technique
  `pass-emploi-tech`, Bitwarden « API Token Scalingo pour Fleet ». La poussée
  lit Scalingo avec lui et l'écrit dans Fleet pour les métriques des bases. Elle refuse de tourner, sans rien
  écrire, si le jeton appartient à un autre compte : un jeton personnel dans
  Fleet arrête la supervision quand son compte s'en va ;
- `SUPERVISION_PG_MOT_DE_PASSE` : le mot de passe de `supervision_elastic` pour
  l'environnement poussé, Bitwarden « PostgreSQL pass-emploi-api-<env> - User
  supervision pour Fleet ».
  Une valeur à la fois, donc une poussée par environnement. Requis seulement
  si l'environnement a une base `postgresql` dans `bases.json` ; absent, la
  poussée s'arrête avant toute lecture de Scalingo et toute écriture ;
- `ES_API_KEY` : une clé qui peut écrire dans Fleet (`feature_fleet.all`,
  `feature_fleetv2.all`) pour pousser, en lecture suffit pour vérifier.

La vérification tourne aussi chaque jour dans GitHub Actions
(`.github/workflows/verification-supervision-bases.yml`, environnement
`Performance-taches-auto-planifiees`, réservé à `master` : secret `ELASTICSEARCH_API_KEY_RESTRICTED_READ_ONLY`, variables
`ES_URL` et `KIBANA_URL`). La clé de ce secret se crée avec [`elasticsearch/acces-github.console`](../../elasticsearch/acces-github.console). Après une poussée, la relancer à la main.

Les intégrations de la stack d'observabilité, elles, restent configurées dans
Kibana → Fleet (cf. [pilotage](../../docs/observabilite/infra/pilotage.md)).

Choix portés par les modèles (`modeles/`), à ne pas défaire :

- **Redis** : `slowlog` désactivé (l'input n'a pas d'option TLS, or un Redis
  avec *Force TLS* n'accepte que TLS → `error sending slowlog get: EOF`) ; `key`
  limité aux files Bull (`redis-bull`), jamais `pattern: '*'`, qui parcourrait
  toutes les clés ; désactivé sur le Redis de connect (une clé par grant
  d'authentification, nombre non borné : la croissance se lit dans `keyspace`).
  Le bloc *SSL* n'est posé que si le Redis a *Force TLS* : sans, il n'accepte
  que le clair (`TLS handshake timeout`).

## PostgreSQL et statistiques SQL

Une intégration PostgreSQL et huit SQL Input, toutes sur la même URL et le même
utilisateur, `supervision_elastic`. Chaque SQL Input appelle une fonction du
schéma `supervision` de la base de l'api (`select * from supervision.<fonction>();`) : le texte des requêtes
SQL vit dans l'api, les fichiers d'ici ne portent que l'appel. Seule exception,
`postgresql-droits-lecteur-<env>` : le contrôle des droits n'appartient pas au
contrôlé. Si les colonnes d'une fonction changent, répercuter dans
[`verifier.sh`](integrations/postgresql/verifier.sh) et dans les dashboards.

| Intégration                      | Package    | Dataset                                                 | Réglages                                                                                                                                                                                                            |
|----------------------------------|------------|---------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `postgresql-api-<env>`           | PostgreSQL | `postgresql.database`, `.bgwriter` (1 min)              | **`activity` désactivé** : le flux livre le texte brut des requêtes en cours, valeurs comprises ; les sessions par état passent par `postgresql-sessions-<env>`. **`statement` désactivé** : une ligne par requête suivie à chaque relevé (≈ 5 000 en prod) ; les requêtes passent par le SQL Input, limité au top 200 ×2. Logs désactivés : pas de fichier de log dans le conteneur |
| `postgresql-statements-<env>`    | SQL Input  | `sql.postgresql_statements`                             | appel de `supervision.statements()` ([`integrations/postgresql/statements.sql`](integrations/postgresql/statements.sql))                                                                                                                       |
| `postgresql-index-stats-<env>`   | SQL Input  | `sql.postgresql_index_stats`                            | appel de `supervision.index_stats()` ([`integrations/postgresql/index_stats.sql`](integrations/postgresql/index_stats.sql))                                                                                                                     |
| `postgresql-table-stats-<env>`   | SQL Input  | `sql.postgresql_table_stats`                            | appel de `supervision.table_stats()` ([`integrations/postgresql/table_stats.sql`](integrations/postgresql/table_stats.sql))                                                                                                                     |
| `postgresql-index-hygiene-<env>` | SQL Input  | `sql.postgresql_index_hygiene`                          | appel de `supervision.index_hygiene()` ([`integrations/postgresql/index_hygiene.sql`](integrations/postgresql/index_hygiene.sql)), *Period* `1h`                                                                                                  |
| `postgresql-activite-<env>`      | SQL Input  | `sql.postgresql_activite`                               | appel de `supervision.activite()` ([`integrations/postgresql/activite.sql`](integrations/postgresql/activite.sql)), *Period* `1m`                                                                                                            |
| `postgresql-verrous-<env>`       | SQL Input  | `sql.postgresql_verrous`                                | appel de `supervision.verrous()` ([`integrations/postgresql/verrous.sql`](integrations/postgresql/verrous.sql)), *Period* `1m` : une ligne par paire session bloquée / session qui bloque, modèle de requête sans valeur |
| `postgresql-sessions-<env>`      | SQL Input  | `sql.postgresql_sessions`                               | appel de `supervision.sessions_par_etat()` ([`integrations/postgresql/sessions_par_etat.sql`](integrations/postgresql/sessions_par_etat.sql)), *Period* `1m` : nombre de sessions par état, sans texte de requête (remplace le flux `activity`) |
| `postgresql-droits-lecteur-<env>` | SQL Input | `sql.postgresql_droits_lecteur`                         | requête SQL lancée par le lecteur lui-même, sans fonction ([`integrations/postgresql/droits_lecteur.sql`](integrations/postgresql/droits_lecteur.sql)), *Period* `1h` : une ligne par droit effectif (`table`, `sequence`, `fonction`, `role`, `attribut`, `CREATE` sur un `schema` ou sur la `base`), l'empreinte (`md5`) de chaque fonction de `supervision` et une ligne `releve`, preuve de vie. Une fonction de l'api se ferait modifier par qui elle contrôle. Objets des extensions exclus (PostGIS : `tiger`, `topology`, `spatial_ref_sys`), sinon l'alerte sonnerait en permanence |

Les SQL Input sont de type **Metrics** : le dataset doit donner
`metrics-sql.<dataset>-default`, sinon ni rétention ni dashboards. Périodes :
[`requetes-sql.json`](requetes-sql.json).

Une requête modifiée se vérifie d'abord sur une base, en lecture seule :
[`integrations/postgresql/verifier.sh`](integrations/postgresql/verifier.sh),
dans un conteneur ponctuel de l'app qui porte la base.

## Mémoire des conteneurs Scalingo (intégration Custom API)

La mémoire **totale** d'un conteneur (heap + hors-heap + agent + cache noyau),
celle sur laquelle Scalingo tue le conteneur, n'est mesurable que par l'API
Scalingo : l'agent co-localisé ne lit pas le cgroup, et la somme des RSS des
processus la sous-estime de ~500 Mo. L'agent dédié interroge donc
`GET /v1/apps/<app>/stats` chaque minute, sans rien ajouter dans les conteneurs
Logstash ([garde-fou 6](../../docs/observabilite/infra/infrastructure.md#garde-fous-jvm--scalingo)).

Programme versionné : [`integrations/scalingo-container-stats.cel`](integrations/scalingo-container-stats.cel).
Il échange le token API contre un JWT, appelle `/stats` pour chaque app de la
liste et émet un document par conteneur. Une app arrêtée (`{"stats":[]}`)
n'émet rien ; un HTTP en erreur émet un document `error.message`.

**Kibana → Fleet → policy `pass-emploi-elastic-agent-<env>` → Add integration →
« Custom API using Common Expression Language »** (package `cel`, à ne pas
confondre avec « Custom API », package `httpjson`, qui n'a pas de champ programme) :

| Champ                                      | Valeur                                                                                              |
|--------------------------------------------|-----------------------------------------------------------------------------------------------------|
| Integration name                           | `scalingo-container-stats-<env>`                                                                    |
| Dataset name                               | `scalingo.container_stats` (saisie libre + Entrée : la liste ne propose que les datasets existants) |
| Resource URL                               | `https://api.osc-secnum-fr1.scalingo.com`                                                           |
| Resource Interval                          | `1m`                                                                                                |
| The CEL program to be run for each polling | contenu de `integrations/scalingo-container-stats.cel`                                              |
| Initial CEL evaluation state               | voir ci-dessous                                                                                     |
| Secret CEL evaluation state                | `api_token: <jeton fleet-supervision, Bitwarden « API Token Scalingo pour Fleet »>`                   |

```yaml
auth_url: https://auth.scalingo.com/v1/tokens/exchange
apps:
  - pass-emploi-logstash-<env>
  - pass-emploi-logstash-process-<env>
```

- **Token** : le *Secret CEL evaluation state* (agent ≥ 9.2) est chiffré par
  Fleet et masqué dans les logs. Sur un agent plus ancien, le champ est absent :
  mettre `api_token` dans l'*Initial CEL evaluation state* et l'ajouter aux
  *Redacted fields* — le programme lit les deux.
- **Région** : les apps Logstash sont sur `osc-secnum-fr1` ; un appel sur
  `osc-fr1` répond `404`.
- **Compte** : un token porte tous les droits de son compte, sans portée ni
  expiration. Le compte technique `pass-emploi-tech` est **collaborateur** des
  seules apps supervisées (api, connect, logstash et logstash-process, en prod et
  en perf) : en *limited*, `/stats` et le jeton d'add-on des bases répondent
  `401`. Le jeton peut donc lire les secrets de ces apps et ouvre toute l'API
  des bases : n'inviter ce compte sur aucune autre app.
- **Tester le programme hors Fleet** avec [`mito`](https://github.com/elastic/mito)
  (le moteur de l'input CEL) : `mito -data state.json integrations/scalingo-container-stats.cel`,
  où `state.json` contient `url`, `auth_url`, `apps` et `secret.api_token`.
- **Après installation** : créer le template `logs-scalingo.container_stats@custom`
  et rejouer le contrôle des rétentions
  ([elasticsearch/metriques](../../elasticsearch/metriques/README.md)).

| Champ produit                                                   | Source `/stats`                                                        |
|-----------------------------------------------------------------|------------------------------------------------------------------------|
| `host.name`                                                     | `<app>-<conteneur>`, aligné sur le `host.name` des agents co-localisés |
| `scalingo.app`, `scalingo.container`, `scalingo.container_type` | nom de l'app, `id` (`worker-1`), type (`worker`)                       |
| `scalingo.memory.usage.bytes`, `.limit.bytes`, `.highest.bytes` | `memory_usage`, `memory_limit`, `highest_memory_usage`                 |
| `scalingo.memory.pct`                                           | `memory_usage / memory_limit` (0–1)                                    |
| `scalingo.swap.usage.bytes`, `.highest.bytes`                   | `swap_usage`, `highest_swap_usage`                                     |
| `scalingo.cpu.usage`                                            | `cpu_usage` (%)                                                        |

## Métriques des instances de bases (intégration Custom API)

CPU, mémoire, swap et disque des instances PostgreSQL et Redis, que les
intégrations PostgreSQL et Redis ne voient pas (Scalingo gère ces instances).
L'API des bases de Scalingo les donne par
`GET https://db-api.osc-secnum-fr1.scalingo.com/api/databases/<addon_id>/metrics`,
avec un jeton propre à chaque base.

Programme versionné : [`integrations/scalingo-database-stats.cel`](integrations/scalingo-database-stats.cel).
Il échange le token API contre un JWT, demande pour chaque base son jeton
(`POST /v1/apps/<app>/addons/<addon_id>/token`), puis ses métriques, et émet un
document par instance : chaque base est un cluster, 2 nœuds de données et des
instances auxiliaires. Une base en erreur émet un document `error.message` à son
nom ; les autres continuent.

Le compte qui porte le token doit être **collaborateur** (pas *limited*) sur
chaque app qui porte une base : un collaborateur limité ne lit pas les
métriques des bases.

La liste des bases, leurs addons, les quotas de leur plan (`disque_inclus_octets`,
`connexions_max`, lus dans la description du plan) et la date de l'autorité sont
remplis à chaque poussée (cf. « Générer, pousser, vérifier »). Le disque inclus
est un quota facturé au-delà, pas une limite qui bloque la base.

**Tests** : contre un faux Scalingo local, avec [`mito`](https://github.com/elastic/mito)
(sans release binaire : `go install github.com/elastic/mito/cmd/mito@latest`) :

```bash
MITO=<chemin de mito> python3 -I -m unittest discover -s kibana/agents/integrations/tests -v
```

| Champ produit                                                   | Source `/metrics`                                         |
|-----------------------------------------------------------------|-----------------------------------------------------------|
| `scalingo.database.nom`, `.app`, `.addon_id`                    | state (`bases`) ; `nom` aussi sur les documents `error.message` |
| `scalingo.database.instance`                                    | `instances_metrics.<id>.instance_id`                      |
| `scalingo.database.role`                                        | `donnees` si l'instance a des données sur disque (`real_disk_size` > 0), sinon `auxiliaire` (composants de haute disponibilité, 128 Mio) |
| `scalingo.database.data_size.bytes`                             | `database_stats.data_size`, si l'API la donne (absente pour certaines bases) |
| `scalingo.database.connexions_max`                              | state, si le plan en fixe                                 |
| `scalingo.database.ca_expire_le`                                | state (`ca_expire_le`) : expiration de l'autorité de certification des bases, si fournie |
| `scalingo.cpu.usage`                                            | `cpu.usage_in_percents` de l'instance (%)                 |
| `scalingo.memory.usage.bytes`, `.limit.bytes`, `.highest.bytes` | `memory_usage`, `memory_limit`, `max_memory_usage`        |
| `scalingo.memory.pct`                                           | `memory_usage / memory_limit` (0–1)                       |
| `scalingo.swap.usage.bytes`                                     | `swap_usage`                                              |
| `scalingo.disk.usage.bytes`, `.inclus.bytes`, `.pct`            | `real_disk_size` de l'instance, quota du plan, rapport (0–1) |
