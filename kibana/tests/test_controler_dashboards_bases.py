"""Lancer depuis la racine du repo : python3 -I -m unittest discover -s kibana/tests -v
« releve » contre un faux Elasticsearch local ; « comparer » sur des relevés écrits à la main.
"""
import http.server, json, os, re, subprocess, sys, tempfile, threading, unittest

DASHBOARDS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'dashboards')
SCRIPT = os.path.join(DASHBOARDS, 'controler-dashboards-bases.py')
NDJSON = os.path.join(DASHBOARDS, 'dashboard-bases-de-donnees.ndjson')
DEPUIS, JUSQU_A = '2026-12-09T07:00:00Z', '2026-12-09T10:00:00Z'


def panneaux_postgresql():
    with open(NDJSON, encoding='utf-8') as fichier:
        lignes = fichier.readlines()
    for ligne in lignes:
        attributs = json.loads(ligne)['attributes']
        if 'PostgreSQL' in attributs['title']:
            return {p['embeddableConfig']['attributes']['title']: p['embeddableConfig']['attributes']['state']['query']['esql']
                    for p in json.loads(attributs['panelsJSON']) if p['type'] == 'vis'}


class FauxElasticsearch(http.server.BaseHTTPRequestHandler):
    corps_recus = []
    reponse = staticmethod(lambda requete: (200, {'columns': [{'name': 'a', 'type': 'long'}], 'values': [[1]]}))

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        FauxElasticsearch.corps_recus.append(corps)
        statut, contenu = FauxElasticsearch.reponse(corps['query'])
        donnees = json.dumps(contenu).encode()
        self.send_response(statut)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(donnees)

    def log_message(self, *args):
        pass


class TestReleve(unittest.TestCase):
    def setUp(self):
        serveur = http.server.HTTPServer(('127.0.0.1', 0), FauxElasticsearch)
        threading.Thread(target=serveur.serve_forever, daemon=True).start()
        self.addCleanup(serveur.shutdown)
        self.addCleanup(serveur.server_close)
        FauxElasticsearch.corps_recus = []
        FauxElasticsearch.reponse = staticmethod(lambda requete: (200, {'columns': [{'name': 'a', 'type': 'long'}], 'values': [[1]]}))
        self.env = {**os.environ, 'ES_URL': f'http://127.0.0.1:{serveur.server_port}', 'ES_API_KEY': 'cle'}

    def releve(self):
        resultat = subprocess.run([sys.executable, '-I', SCRIPT, 'releve', '--base', 'postgresql-api-prod', '--depuis', DEPUIS, '--jusqu-a', JUSQU_A],
                                  capture_output=True, text=True, env=self.env, timeout=60)
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        return json.loads(resultat.stdout)

    def test_un_resultat_par_panneau_du_dashboard_postgresql(self):
        releve = self.releve()
        self.assertEqual(set(releve), set(panneaux_postgresql()))
        self.assertEqual(releve['Requêtes les plus appelées'], {'colonnes': ['a'], 'lignes': 1, 'erreur': None})

    def test_parametres_du_dashboard_remplis(self):
        self.releve()
        self.assertEqual(len(FauxElasticsearch.corps_recus), len(panneaux_postgresql()))
        for corps in FauxElasticsearch.corps_recus:
            parametres = {nom: valeur for p in corps['params'] for nom, valeur in p.items()}
            with self.subTest(corps['query'].partition('\n')[0]):
                for nom in re.findall(r'\?(\w+)', corps['query']):
                    self.assertTrue(parametres.get(nom), f'?{nom} sans valeur')
                self.assertEqual(corps['filter'], {'range': {'@timestamp': {'gte': DEPUIS, 'lte': JUSQU_A}}})
        parametres_envoyes = {nom: valeur for corps in FauxElasticsearch.corps_recus for p in corps['params'] for nom, valeur in p.items()}
        self.assertEqual(parametres_envoyes['base'], 'postgresql-api-prod')
        self.assertEqual(parametres_envoyes['table'], 'toutes')
        self.assertEqual((parametres_envoyes['_tstart'], parametres_envoyes['_tend']), (DEPUIS, JUSQU_A))

    def test_avertissement_sur_stderr_si_des_panneaux_sont_en_erreur(self):
        FauxElasticsearch.reponse = staticmethod(lambda requete: (401, {'error': 'cle invalide'}))
        resultat = subprocess.run([sys.executable, '-I', SCRIPT, 'releve', '--base', 'postgresql-api-prod', '--depuis', DEPUIS, '--jusqu-a', JUSQU_A],
                                  capture_output=True, text=True, env=self.env, timeout=60)
        self.assertEqual(resultat.returncode, 0)
        nombre = len(panneaux_postgresql())
        self.assertIn(f'{nombre} panneau(x) sur {nombre} en erreur', resultat.stderr)

    def test_pas_d_avertissement_si_aucun_panneau_en_erreur(self):
        resultat = subprocess.run([sys.executable, '-I', SCRIPT, 'releve', '--base', 'postgresql-api-prod', '--depuis', DEPUIS, '--jusqu-a', JUSQU_A],
                                  capture_output=True, text=True, env=self.env, timeout=60)
        self.assertEqual(resultat.stderr, '')

    def test_requete_invalide_notee_en_erreur_sans_arreter_le_releve(self):
        FauxElasticsearch.reponse = staticmethod(lambda requete: (400, {'error': {'reason': 'colonne inconnue'}}) if 'postgresql_verrous' in requete
                                                 else (200, {'columns': [{'name': 'a', 'type': 'long'}], 'values': []}))
        releve = self.releve()
        self.assertIn('colonne inconnue', releve['Sessions qui en bloquent d\'autres']['erreur'])
        self.assertEqual(releve['Sessions qui en bloquent d\'autres']['colonnes'], [])
        self.assertEqual(releve['Requêtes les plus appelées'], {'colonnes': ['a'], 'lignes': 0, 'erreur': None})


def panneau(colonnes=('a',), lignes=1, erreur=None):
    return {'colonnes': list(colonnes), 'lignes': lignes, 'erreur': erreur}


class TestComparer(unittest.TestCase):
    def comparer(self, avant, apres, *options):
        with tempfile.TemporaryDirectory() as dossier:
            fichiers = []
            for nom, releve in (('avant.json', avant), ('apres.json', apres)):
                chemin = os.path.join(dossier, nom)
                with open(chemin, 'w', encoding='utf-8') as fichier:
                    json.dump(releve, fichier)
                fichiers.append(chemin)
            return subprocess.run([sys.executable, '-I', SCRIPT, 'comparer', *fichiers, *options], capture_output=True, text=True, timeout=60)

    def test_colonne_renommee_n_est_pas_une_regression_et_est_affichee(self):
        resultat = self.comparer({'P': panneau(colonnes=('n', 'postgresql.activity.state'))}, {'P': panneau(colonnes=('n', 'sql.metrics.etat'))},
                                 '--colonne-renommee', 'postgresql.activity.state=sql.metrics.etat')
        self.assertEqual(resultat.returncode, 0, resultat.stdout)
        self.assertIn('P : postgresql.activity.state → sql.metrics.etat', resultat.stdout)

    def test_colonne_renommee_repetable(self):
        resultat = self.comparer({'P': panneau(colonnes=('a', 'b')), 'Q': panneau(colonnes=('c',))}, {'P': panneau(colonnes=('x', 'b')), 'Q': panneau(colonnes=('y',))},
                                 '--colonne-renommee', 'a=x', '--colonne-renommee', 'c=y')
        self.assertEqual(resultat.returncode, 0, resultat.stdout)

    def test_regression_si_les_colonnes_changent_au_dela_du_renommage(self):
        resultat = self.comparer({'P': panneau(colonnes=('a', 'b'))}, {'P': panneau(colonnes=('x',))}, '--colonne-renommee', 'a=x')
        self.assertEqual(resultat.returncode, 1)
        self.assertIn('colonnes', resultat.stdout)

    def test_renommage_non_affiche_s_il_ne_sert_pas(self):
        resultat = self.comparer({'P': panneau(colonnes=('b',))}, {'P': panneau(colonnes=('b',))}, '--colonne-renommee', 'a=x')
        self.assertEqual(resultat.returncode, 0, resultat.stdout)
        self.assertNotIn('→', resultat.stdout)

    def test_colonne_renommee_mal_formee_refusee(self):
        resultat = self.comparer({'P': panneau()}, {'P': panneau()}, '--colonne-renommee', 'sans-egal')
        self.assertEqual(resultat.returncode, 2)

    def test_regression_si_erreurs_de_collecte_apres(self):
        resultat = self.comparer({'Erreurs de collecte': panneau(lignes=0)}, {'Erreurs de collecte': panneau(lignes=2)})
        self.assertEqual(resultat.returncode, 1)
        self.assertIn('Erreurs de collecte : 0 ligne(s) avant, 2 après', resultat.stdout)

    def test_regression_si_erreurs_de_collecte_apres_meme_si_deja_avant(self):
        resultat = self.comparer({'Erreurs de collecte': panneau(lignes=3)}, {'Erreurs de collecte': panneau(lignes=1)})
        self.assertEqual(resultat.returncode, 1)
        self.assertIn('3 ligne(s) avant, 1 après', resultat.stdout)

    def test_pas_de_regression_sans_erreurs_de_collecte_apres(self):
        resultat = self.comparer({'Erreurs de collecte': panneau(lignes=3)}, {'Erreurs de collecte': panneau(lignes=0)})
        self.assertEqual(resultat.returncode, 0, resultat.stdout)

    def test_regression_si_panneau_vide_apres(self):
        resultat = self.comparer({'P': panneau(lignes=3)}, {'P': panneau(lignes=0)})
        self.assertEqual(resultat.returncode, 1)
        self.assertIn('P', resultat.stdout)

    def test_regression_si_colonnes_changent(self):
        resultat = self.comparer({'P': panneau(colonnes=('a', 'b'))}, {'P': panneau(colonnes=('a',))})
        self.assertEqual(resultat.returncode, 1)
        self.assertIn('colonnes', resultat.stdout)

    def test_regression_si_erreur_apres(self):
        resultat = self.comparer({'P': panneau()}, {'P': panneau(colonnes=(), lignes=0, erreur='HTTP 400')})
        self.assertEqual(resultat.returncode, 1)
        self.assertIn('HTTP 400', resultat.stdout)

    def test_regression_si_panneau_absent_apres(self):
        resultat = self.comparer({'P': panneau()}, {})
        self.assertEqual(resultat.returncode, 1)

    def test_pas_de_regression_si_vide_des_deux_cotes(self):
        resultat = self.comparer({'P': panneau(lignes=0), 'Q': panneau()}, {'P': panneau(lignes=0), 'Q': panneau(lignes=7)})
        self.assertEqual(resultat.returncode, 0, resultat.stdout)
        self.assertIn('P', resultat.stdout)
        self.assertNotIn('Q', resultat.stdout)

    def test_echec_si_la_reference_avant_est_en_erreur(self):
        resultat = self.comparer({'P': panneau(colonnes=(), lignes=0, erreur='HTTP 401'), 'Q': panneau()}, {'P': panneau(), 'Q': panneau()})
        self.assertEqual(resultat.returncode, 1)
        self.assertIn('référence avant', resultat.stdout)
        self.assertIn('P', resultat.stdout)
        self.assertNotIn('Q :', resultat.stdout)


if __name__ == '__main__':
    unittest.main()
