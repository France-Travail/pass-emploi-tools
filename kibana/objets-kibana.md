# Objets Kibana versionnés

Tout ce qui est configuré dans Kibana pour la supervision est versionné ici, et
se rejoue à l'identique sur un cluster vide. Deux formats :

- **`.ndjson`** : export de *Saved objects* (dashboards, sessions Discover, avec
  leurs data views et tags), importé par la page *Saved objects* ;
- **`.console`** : requêtes Dev Tools (SLO, règles d'alerte, ILM et templates).

Les identifiants sont conservés à l'import : les messages des alertes Tchap
et cette doc pointent vers les objets par leur id.

## Dashboards

| Dashboard | Fichier | Usage |
|---|---|---|
| [[Pass Emploi] SLO de Prod](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/dashboards#/view/b7c1e0d2-5f43-4a8e-9c61-2d8f3a9e7b14) | [`dashboards/dashboard-slo.ndjson`](dashboards/dashboard-slo.ndjson) | statut des SLO, cf. [routine](../docs/observabilite/routine-surveillance.md#promesses-utilisateurs-slo) |
| [[Pass Emploi] Supervision Stack d'Observabilité](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/dashboards#/view/fd40a516-c323-4e5e-91e5-1328b8b1a78d) | [`dashboards/dashboard-supervision-stack-observabilite.ndjson`](dashboards/dashboard-supervision-stack-observabilite.ndjson) | chaîne de logs, cf. [routine](../docs/observabilite/routine-surveillance.md#chaque-semaine-15-min) |
| [[Pass Emploi] Diagnostic d'erreurs - Entrée](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/dashboards#/view/eb348ed9-3bc2-4204-a5c2-c31465731c74) | [`dashboards/dashboard-diagnostic-erreurs.ndjson`](dashboards/dashboard-diagnostic-erreurs.ndjson) | point d'entrée du diagnostic d'erreurs : taux d'échec, échecs par app, échecs Router contre App ; oriente vers les deux suivants |
| [[Pass Emploi] Diagnostic d'erreurs - Apps](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/dashboards#/view/014dae91-507a-44de-b782-72e5eddbab74) | [`dashboards/dashboard-diagnostic-erreurs.ndjson`](dashboards/dashboard-diagnostic-erreurs.ndjson) | erreurs applicatives : top erreurs par app, routes en échec, échecs et pannes de transport partenaires, messages d'erreur |
| [[Pass Emploi] Diagnostic d'erreurs - Robots / scan](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/dashboards#/view/2fb2f360-3d6f-4efc-84b0-1d6c8788e8e6) | [`dashboards/dashboard-diagnostic-erreurs.ndjson`](dashboards/dashboard-diagnostic-erreurs.ndjson) | bruit des robots et scanners : 404, IP, user agents, 401 |
| [[Pass Emploi] Bases de données - PostgreSQL](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/dashboards#/view/66b0c0ac-d034-489b-ab0a-7b07539074ff) | [`dashboards/dashboard-bases-de-donnees.ndjson`](dashboards/dashboard-bases-de-donnees.ndjson) | PostgreSQL de l'api : mémoire, disque, CPU, connexions, cache ; requêtes lentes (moyenne et P95/P99), les plus appelées ; tables lues sans index, index jamais utilisés |
| [[Pass Emploi] Bases de données - Redis](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/dashboards#/view/86b702ee-b9c7-4344-91ef-a10a50405ed5) | [`dashboards/dashboard-bases-de-donnees.ndjson`](dashboards/dashboard-bases-de-donnees.ndjson) | Redis de l'api et de connect : mémoire face à la limite du conteneur, activité, clients, clés, files de jobs Bull |

Les dashboards des bases ne sont pas génériques : le dashboard Redis associe
chaque adresse à une base dans ses requêtes (`pa-back-prod-2395` → `redis-api-prod`,
`pass-emploi-connect-3919` → `redis-connect-prod`) ; l'environnement se lit dans
le nom de la base (`…-perf`) ou de l'agent (`…-elastic-agent-perf-…`). Un Redis
qui change d'adresse, ou la perf, se règle en modifiant ces requêtes dans Kibana,
puis en réexportant le fichier.

Les dashboards des bases sont générés par `dashboards/generer-dashboards-bases.py` (`python3 -I`, mode d'emploi en
tête du script). Avant de changer ce qui alimente le dashboard PostgreSQL (utilisateur de l'agent, requêtes de
collecte), relever les données de chaque panneau, puis recommencer après et comparer :

```bash
export ES_URL=… ES_API_KEY=…   # clé en lecture
python3 -I kibana/dashboards/controler-dashboards-bases.py releve --base postgresql-api-prod --depuis <ISO> --jusqu-a <ISO> > avant.json
python3 -I kibana/dashboards/controler-dashboards-bases.py comparer avant.json apres.json   # code 1 : panneau vidé, colonnes changées, en erreur, ou en erreur dans avant.json, « Erreurs de collecte » non vide après
python3 -I kibana/dashboards/controler-dashboards-bases.py comparer avant.json apres.json --colonne-renommee postgresql.activity.state=sql.metrics.etat
```

Les deux relevés se font sur une fenêtre de même durée, `releve` avertit sur stderr si des panneaux sont en erreur (un relevé « avant » en erreur est à refaire : `comparer` échoue) ; les panneaux vides des deux côtés sont listés sans faire échouer la comparaison. Le panneau « Erreurs de collecte » doit être vide après, même s'il ne l'était pas avant : `comparer` affiche ses lignes avant et après. `--colonne-renommee ANCIENNE=NOUVELLE`, répétable, annonce une colonne renommée par le changement : un panneau dont les colonnes ne diffèrent que de ce renommage n'est pas une régression, et chaque renommage appliqué est affiché.

## Sessions Discover

Chaque session est le lien « À vérifier » d'une alerte : elle ouvre directement
les logs à examiner.

| Session | Fichier | Alerte | Contenu |
|---|---|---|---|
| [[Pass Emploi] Logs de Prod - Échecs partenaires](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/discover#/view/a28897ac-ecb1-4b4f-b413-0340c7241293) | [`discovers/applicatives/discover-session-prod-erreurs-partenaires.ndjson`](discovers/applicatives/discover-session-prod-erreurs-partenaires.ndjson) | A1 | `external_api_call` en échec, un onglet par famille de clients : Milo, France Travail, `*ApiClient`, OIDC |
| [[Pass Emploi] Logs de Prod - Erreurs serveur 5xx](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/discover#/view/d076df50-1625-443b-978c-1aa9a1288e73) | [`discovers/applicatives/discover-session-prod-erreurs-5xx.ndjson`](discovers/applicatives/discover-session-prod-erreurs-5xx.ndjson) | A6 | `request_failed` de l'api, motif et `trace.id` |
| [[Pass Emploi] Logs de Prod - Erreurs d'authentification](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/discover#/view/1c0dfc0f-0534-4031-81c6-cee0d1c55de8) | [`discovers/applicatives/discover-session-prod-erreurs-authentification.ndjson`](discovers/applicatives/discover-session-prod-erreurs-authentification.ndjson) | SLO3 | `auth_failed` ; répartition par IDP dans l'onglet *Field statistics* |
| [[Pass Emploi] Logs de Prod - Erreurs base de données](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/discover#/view/c4dfc122-1edc-42b2-973d-98ac7b127211) | [`discovers/applicatives/discover-session-prod-erreurs-base-de-donnees.ndjson`](discovers/applicatives/discover-session-prod-erreurs-base-de-donnees.ndjson) | A6 | erreurs Sequelize de tous les logs de prod, réparties par `error.type` |
| [[Pass Emploi] Logs de Prod - DLQ Logstash Process](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/discover#/view/97e2d85f-7bd2-49df-86b3-2ffc290bbe69) | [`discovers/stack-observabilite/discover-session-prod-logstash-process-rejet-dlq.ndjson`](discovers/stack-observabilite/discover-session-prod-logstash-process-rejet-dlq.ndjson) | M1a | logs non indexés pour une cause non détectée par Logstash (DLQ), prod |
| [[Pass Emploi] Logs Hors-Prod - DLQ Logstash Process](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/discover#/view/e5bec6b4-0ae3-47b1-8bb5-2e9bf77493a4) | [`discovers/stack-observabilite/discover-session-hors-prod-logstash-process-rejet-dlq.ndjson`](discovers/stack-observabilite/discover-session-hors-prod-logstash-process-rejet-dlq.ndjson) | M1b | idem, staging et perf |
| [[Pass Emploi] Logs de Prod - Erreurs de traitement Logstash Process](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/discover#/view/f10de9e3-0fdd-4761-9d44-bacc96504e17) | [`discovers/stack-observabilite/discover-session-prod-logstash-process-traitement-failures.ndjson`](discovers/stack-observabilite/discover-session-prod-logstash-process-traitement-failures.ndjson) | M2a | logs non indexés à cause d'une erreur de transformation détectée par Logstash, prod |
| [[Pass Emploi] Logs Hors-Prod - Erreurs de traitement Logstash Process](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/discover#/view/716175ed-b2a0-4fe1-8f9d-1892d04dbe92) | [`discovers/stack-observabilite/discover-session-hors-prod-logstash-process-traitement-failures.ndjson`](discovers/stack-observabilite/discover-session-hors-prod-logstash-process-traitement-failures.ndjson) | M2b | idem, staging et perf |
| [[Pass Emploi] Historique ILM - Index hors rétention](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/discover#/view/3f3c69ef-e515-4be4-b679-eff837c92ecb) | [`discovers/stack-observabilite/discover-session-elasticsearch-index-hors-retention-ilm.ndjson`](discovers/stack-observabilite/discover-session-elasticsearch-index-hors-retention-ilm.ndjson) | 10 | index de nos flux en échec ILM ou sur une policy par défaut, d'après l'historique ILM |
| [[Pass Emploi] Logs de Prod - Jobs](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/discover#/view/c0d38bba-66ef-4b68-8a10-4d786f6a9f4a) | [`discovers/applicatives/discover-session-prod-jobs.ndjson`](discovers/applicatives/discover-session-prod-jobs.ndjson) | A5a | onglets « Jobs en échec » (`job_crashed`, erreur, stack) et « Exécutions » (`job_completed` par job, statut, durée) |
| [[Pass Emploi] Logs Hors-Prod - Jobs](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/discover#/view/16da36f4-a88e-4c01-b34f-e361a5292740) | [`discovers/applicatives/discover-session-hors-prod-jobs.ndjson`](discovers/applicatives/discover-session-hors-prod-jobs.ndjson) | A5b | idem, staging et perf |
| [[Pass Emploi] Alertes externes de Prod - Événements Scalingo](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/discover#/view/bb62451a-d9e9-4141-ab6f-2bda0e384e87) | [`discovers/webhooks/discover-session-prod-alertes-scalingo.ndjson`](discovers/webhooks/discover-session-prod-alertes-scalingo.ndjson) | A4a, M6a | événements des notifiers Scalingo de prod : onglets « Incidents » (`labels.categorie : incident`) et « Infra » |
| [[Pass Emploi] Alertes externes Hors-Prod - Événements Scalingo](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/discover#/view/33bed466-9d68-4789-a723-aeea34e6cd93) | [`discovers/webhooks/discover-session-hors-prod-alertes-scalingo.ndjson`](discovers/webhooks/discover-session-hors-prod-alertes-scalingo.ndjson) | A4b, M6b | idem, staging et perf |
| [[Pass Emploi] Alertes externes - CVE Dependabot](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/discover#/view/ece3e409-0679-4bcb-a675-ae7dfb092c19) | [`discovers/webhooks/discover-session-prod-alertes-github-cve.ndjson`](discovers/webhooks/discover-session-prod-alertes-github-cve.ndjson) | S1 | CVE high et critical ouvertes, par repo, avec leur score |
| [[Pass Emploi] Alertes externes - Rejets (failure store)](https://pass-emploi.kb.eu-west-3.aws.elastic-cloud.com/app/discover#/view/861dbdf4-5086-498b-aff6-4d9d68ceb1f4) | [`discovers/webhooks/discover-session-alertes-externes-rejets.ndjson`](discovers/webhooks/discover-session-alertes-externes-rejets.ndjson) | 14 | payloads Scalingo et GitHub rejetés : `error.type`, `error.message`, `document.index` |

## Requêtes Dev Tools

| Fichier | Contenu |
|---|---|
| [`slo/generated/1-slos.console`](slo/generated/1-slos.console) | les SLO, **générés** depuis `slo/_modele.console` et `slo/seuils.json` (objectifs) |
| [`rules/generated/2-rules-applicatives.console`](rules/generated/2-rules-applicatives.console) | règles SLO1, SLO3, A1, A4a à A13, cf. [alertes applicatives](../docs/observabilite/alertes.md) |
| [`rules/generated/3-rules-stack-observabilite.console`](rules/generated/3-rules-stack-observabilite.console) | règles M1 à M10 et M13, cf. [alertes de la stack](../docs/observabilite/infra/alertes-stack-observabilite.md) |
| [`rules/generated/1-rules-securite.console`](rules/generated/1-rules-securite.console) | règle S1, cf. [alertes de sécurité](../docs/observabilite/alertes-securite.md) |
| [`rules/generated/4-rules-tchap.console`](rules/generated/4-rules-tchap.console) | règle « Tchap - Envoi en échec », sans action |
| [`rules/generated/5-rules-tchap-expiration-bot.console`](rules/generated/5-rules-tchap-expiration-bot.console) | règle « Tchap - Expiration du compte bot » (l'index de sa date : [`elasticsearch/tchap-expiration-bot.console`](../elasticsearch/tchap-expiration-bot.console)), cf. [runbook](../docs/observabilite/runbooks/runbook-tchap-expiration-bot.md) |
| [`workflows/tchap/`](workflows/tchap/README.md) | connecteur Tchap et Workflows de notification (tchap-client, un par salon) |

Les objets Elasticsearch (rétentions, templates, ingest pipelines) sont dans [`elasticsearch/`](../elasticsearch/README.md).

## Importer

### Dashboards et sessions Discover (`.ndjson`)

1. Ouvrir la page **Saved objects** depuis la barre de recherche (`Ctrl + /`).
2. **Import**, choisir le fichier `.ndjson`.
3. Garder la détection des objets existants et choisir l'**écrasement
   automatique** des conflits. Ne pas choisir la création d'objets avec de
   nouveaux identifiants : les liens des alertes ne pointeraient plus dessus.
4. Importer.

Chaque fichier embarque ses data views et ses tags : l'ordre d'import est libre.
Écraser une data view partagée (par exemple `logs-prod-default,logs-router-prod-default`)
remplace aussi ses réglages d'affichage, sans effet sur les données.

### SLO et règles (`.console`)

Copier le fichier entier dans Dev Tools et exécuter toutes ses requêtes, dans l'ordre :
`slo/generated/1-slos.console`, puis `rules/generated/2-rules-applicatives.console`,
`3-rules-stack-observabilite.console`, `1-rules-securite.console`, `4-rules-tchap.console`
et `5-rules-tchap-expiration-bot.console`. Avant ce dernier, rejouer
`../elasticsearch/tchap-expiration-bot.console`, qui crée le pipeline et l'index qu'il lit.

**Idempotent** : chaque SLO et chaque règle est supprimé puis recréé avec le même
id (`DELETE` puis `POST`). On rejoue le fichier entier, que l'objet existe déjà ou
non : le `DELETE` d'un objet absent répond 404, sans effet sur la suite. Un objet
recréé perd son historique (alertes d'une règle, calcul des 30 jours d'un SLO, que
Kibana refait : les règles burn rate peuvent sonner à tort pendant ce calcul). Une
règle désactivée dans l'interface est réactivée.

Les règles sur les événements Scalingo et GitHub (A4a à A4d, M6a, M6b, M13, S1)
supposent leur collecte en place : cf. sa
[mise en service](../docs/observabilite/infra/collecte/webhooks/README.md#mise-en-service).

**Repartir d'un Kibana propre** : les fichiers ne suppriment que les objets
qu'ils décrivent. Une règle ou un SLO créé à la main, ou retiré des sources,
reste en place tant qu'on ne le supprime pas. Pour aligner Kibana sur les sources :

1. *Stack Management* → *Rules* : sélectionner toutes les règles, **Delete**.
2. *Observability* → *SLOs* : supprimer chaque SLO. Pour les lister :
   `GET kbn:/api/observability/slos?perPage=100`.
3. Rejouer les fichiers dans l'ordre ci-dessus.

**Après un déploiement par l'API avec une clé API** (script, `curl` avec
`Authorization: ApiKey …`, plutôt que Dev Tools avec sa session) : chaque règle
créée ou modifiée tourne avec **cette clé**, sans clé à elle
(`api_key_created_by_user: true`). Quand la clé expire, la règle échoue en
`security_exception` à chaque exécution, et personne n'est prévenu (déjà arrivé :
8 règles muettes pendant 6 h). Juste après le déploiement, depuis
une session Kibana : *Stack Management* → *Rules*, sélectionner toutes les
règles, action **Update API keys**. Chaque règle reçoit une clé à elle, au nom
de ce compte, sans expiration. Vérifier ensuite qu'aucune règle active ne
tourne plus avec la clé de l'appelant :
```
GET kbn:/api/alerting/rules/_find?per_page=200&filter=alert.attributes.enabled:true
```
Dans la réponse, aucune règle ne doit avoir `"api_key_created_by_user": true`
(le champ n'est pas filtrable). Une règle modifiée dans Dev Tools ou dans
l'interface reçoit directement une clé à elle.

## Modifier un objet

Modifier dans Kibana, puis réexporter par-dessus le fichier versionné :

- **dashboard ou session Discover** : page *Saved objects*, sélectionner l'objet,
  **Export** avec *Include related objects* ;
- **règle d'alerte** (mode d'emploi détaillé : [`rules/README.md`](rules/README.md)) :
  les fichiers de `rules/generated/` et de
  `workflows/tchap/generated/` sont **générés** (ils le disent en tête) : ne pas
  les modifier, ils seraient écrasés et le check de la PR échouerait. Modifier
  la source, dans `rules/<n>-<périmètre>/` :
  - la règle : son fichier `<code>.json` (le JSON de la règle Kibana, et son message
    au format pivot dans `_message`) ;
  - l'objectif ou un seuil de burn rate d'un SLO : `slo/seuils.json` ;
  - le texte autour des règles (commentaires, autres requêtes) : `_modele.console`,
    où `@@REGLE <code>@@` marque la place de chaque règle ;
  - le tableau de la page `alertes-*.md` correspondante, si le seuil ou le
    principe change.

  Puis régénérer et commiter le tout :
  ```bash
  python3 -I rules/scripts/generer-regles-alerting.py
  python3 -I rules/scripts/generer-notifications-tchap.py
  ```
  Déployer ensuite le bloc de `slo/generated/` ou de `rules/generated/` dans Dev Tools
  (manuellement).
  Sur chaque PR, le workflow GitHub
  [`elastic-rules-and-workflows-checks.yml`](../.github/workflows/elastic-rules-and-workflows-checks.yml)
  échoue si un fichier généré ne correspond plus à ses sources, ou si une règle
  viole les contrôles des générateurs (`_message` absent ou invalide, salon
  inconnu, règle ES|QL hors `@timestamp`).
