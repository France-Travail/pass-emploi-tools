"""Lancer depuis la racine du repo : python3 -I -m unittest discover -s kibana/tests -v"""
import http.server, json, os, subprocess, sys, tempfile, threading, unittest

SUPERVISION = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(SUPERVISION, 'dashboards', 'generer-dashboards-bases.py')
VERSIONNE = os.path.join(SUPERVISION, 'dashboards', 'dashboard-bases-de-donnees.ndjson')


def generer():
    with tempfile.TemporaryDirectory() as dossier:
        sortie = os.path.join(dossier, 'dashboards.ndjson')
        resultat = subprocess.run([sys.executable, '-I', SCRIPT, '--sortie', sortie], capture_output=True, text=True,
                                  env={k: v for k, v in os.environ.items() if k not in ('ES_URL', 'ES_API_KEY')})
        return resultat, (open(sortie).read() if os.path.exists(sortie) else '')


class TestGenerateurDashboardsBases(unittest.TestCase):
    def test_dashboards_generes_a_jour(self):
        resultat, contenu = generer()
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertEqual(contenu, open(VERSIONNE).read())

    def test_aucune_adresse_de_base_en_dur(self):
        contenu = open(VERSIONNE).read()
        for interdit in ('scalingo-dbs.com', 'dbs.scalingo.com', 'pa-back-prod', 'pass-emploi-connect-3919', 'service.address'):
            with self.subTest(interdit):
                self.assertNotIn(interdit, contenu)

    def test_plus_aucun_panneau_sur_postgresql_activity(self):
        contenu = open(VERSIONNE).read()
        self.assertNotIn('metrics-postgresql.activity', contenu)
        self.assertNotIn('postgresql.activity', contenu)

    def test_sessions_par_etat_lues_dans_la_collecte_de_la_base(self):
        requetes = []
        for ligne in open(VERSIONNE):
            for panneau in json.loads(json.loads(ligne)['attributes']['panelsJSON']):
                attributs = panneau['embeddableConfig'].get('attributes', {})
                if attributs.get('title') == "Connexions en train d'exécuter une requête":
                    requetes.append(attributs['state']['query']['esql'])
        self.assertEqual(len(requetes), 1)
        self.assertEqual(requetes[0], (
            'FROM metrics-sql.postgresql_sessions-*\n'
            '| WHERE MV_CONTAINS(?base, labels.base) AND sql.metrics.etat IN ("active", "idle in transaction")\n'
            '| STATS connexions = MAX(sql.metrics.nombre) BY tranche = BUCKET(@timestamp, 50, ?_tstart, ?_tend), sql.metrics.etat'))

    def test_selecteurs_identiques_aux_labels_des_integrations_generees(self):
        noms = {'postgresql': set(), 'redis': set()}
        dossier = os.path.join(SUPERVISION, 'agents', 'generated')
        for env in os.listdir(dossier):
            for fichier in os.listdir(os.path.join(dossier, env)):
                integration = json.load(open(os.path.join(dossier, env, fichier)))
                if integration['package']['name'] in noms:
                    for entree in integration['inputs'].values():
                        for flux in (entree.get('streams') or {}).values():
                            if 'processors' in (flux.get('vars') or {}):
                                noms[integration['package']['name']].add(flux['vars']['processors'].split('base: ')[1].strip())
        for ligne in open(VERSIONNE):
            attributs = json.loads(ligne)['attributes']
            controles = {c['config']['variable_name']: c['config'] for c in attributs['pinned_panels']['panels'].values()}
            type_ = 'postgresql' if 'PostgreSQL' in attributs['title'] else 'redis'
            with self.subTest(attributs['title']):
                self.assertEqual(set(controles['base']['available_options']), noms[type_])


class FauxElasticsearch(http.server.BaseHTTPRequestHandler):
    requetes = []

    def do_POST(self):
        FauxElasticsearch.requetes.append(json.loads(self.rfile.read(int(self.headers['Content-Length'])))['query'])
        corps = json.dumps({'columns': []}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *args):
        pass


class TestValiderSauf(unittest.TestCase):
    def test_sauf_n_interroge_pas_les_index_exclus(self):
        serveur = http.server.HTTPServer(('127.0.0.1', 0), FauxElasticsearch)
        threading.Thread(target=serveur.serve_forever, daemon=True).start()
        self.addCleanup(serveur.shutdown)
        FauxElasticsearch.requetes = []
        env = {**os.environ, 'ES_URL': f'http://127.0.0.1:{serveur.server_port}', 'ES_API_KEY': 'cle'}
        resultat = subprocess.run([sys.executable, '-I', SCRIPT, '--valider', '--sauf', 'logs-elastic_agent'],
                                  capture_output=True, text=True, env=env, timeout=60)
        self.assertTrue(FauxElasticsearch.requetes)
        self.assertFalse([r for r in FauxElasticsearch.requetes if 'logs-elastic_agent' in r])
        self.assertIn('ignorée', resultat.stdout)
