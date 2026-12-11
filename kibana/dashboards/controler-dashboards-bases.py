"""Contrôle de non-régression des données du dashboard « Bases de données - PostgreSQL ».

Usage :
  python3 -I controler-dashboards-bases.py releve --base <nom> --depuis <ISO> --jusqu-a <ISO> > releve.json
      exécute la requête de chaque panneau (ES_URL, ES_API_KEY en lecture) et note ses colonnes et son nombre de lignes
  python3 -I controler-dashboards-bases.py comparer avant.json apres.json [--colonne-renommee ANCIENNE=NOUVELLE ...]
      code 1 si un panneau qui avait des lignes n'en a plus, change de colonnes, ou passe en erreur,
      si « Erreurs de collecte » a des lignes après, ou si un panneau est en erreur dans la référence
      « avant » (elle ne prouve rien : la refaire) ; un changement de colonnes qui n'est qu'un renommage
      annoncé par --colonne-renommee n'en est pas un
"""
import argparse, json, os, re, sys, urllib.error, urllib.request

NDJSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dashboard-bases-de-donnees.ndjson')


def dashboard_postgresql():
    with open(NDJSON, encoding='utf-8') as fichier:
        lignes = fichier.readlines()
    for ligne in lignes:
        attributs = json.loads(ligne)['attributes']
        if 'PostgreSQL' in attributs['title']:
            requetes = {p['embeddableConfig']['attributes']['title']: p['embeddableConfig']['attributes']['state']['query']['esql']
                        for p in json.loads(attributs['panelsJSON']) if p['type'] == 'vis'}
            defauts = {c['config']['variable_name']: c['config']['selected_options'][0] for c in attributs['pinned_panels']['panels'].values()}
            return requetes, defauts
    sys.exit(f'aucun dashboard PostgreSQL dans {NDJSON}')


def interroger(esql, parametres, depuis, jusqu_a):
    corps = {'query': esql, 'params': [{nom: valeur} for nom, valeur in parametres.items() if '?' + nom in esql],
             'filter': {'range': {'@timestamp': {'gte': depuis, 'lte': jusqu_a}}}}
    requete = urllib.request.Request(os.environ['ES_URL'].rstrip('/') + '/_query', data=json.dumps(corps).encode(), method='POST',
                                     headers={'Authorization': 'ApiKey ' + os.environ['ES_API_KEY'], 'Content-Type': 'application/json'})
    reponse = json.load(urllib.request.urlopen(requete, timeout=120))
    return [c['name'] for c in reponse['columns']], len(reponse['values'])


def releve(base, depuis, jusqu_a):
    requetes, defauts = dashboard_postgresql()
    parametres = {**defauts, 'base': base, '_tstart': depuis, '_tend': jusqu_a}
    resultat = {}
    for titre, esql in requetes.items():
        try:
            colonnes, lignes = interroger(esql, parametres, depuis, jusqu_a)
            resultat[titre] = {'colonnes': colonnes, 'lignes': lignes, 'erreur': None}
        except urllib.error.HTTPError as e:
            resultat[titre] = {'colonnes': [], 'lignes': 0, 'erreur': f'HTTP {e.code} : {e.read().decode(errors="replace")[:300]}'}
        except (urllib.error.URLError, TimeoutError) as e:
            resultat[titre] = {'colonnes': [], 'lignes': 0, 'erreur': f'{type(e).__name__} : {str(e)[:300]}'}
    return resultat


def comparer(avant, apres, renommages=None):
    renommages = renommages or {}
    regressions, vides, renommages_appliques = [], [], []
    for titre, a in avant.items():
        if a['erreur']:
            regressions.append(f'{titre} : en erreur dans la référence avant ({a["erreur"][:100]}), refaire le relevé avant')
            continue
        p = apres.get(titre)
        if p is None:
            regressions.append(f'{titre} : absent du relevé après')
        elif p['erreur']:
            regressions.append(f'{titre} : en erreur après ({p["erreur"]})')
        elif [renommages.get(c, c) for c in a['colonnes']] != p['colonnes']:
            regressions.append(f'{titre} : colonnes {a["colonnes"]} avant, {p["colonnes"]} après')
        elif titre.startswith('Erreurs de collecte'):
            if p['lignes']:
                regressions.append(f'{titre} : {a["lignes"]} ligne(s) avant, {p["lignes"]} après')
        elif a['lignes'] and not p['lignes']:
            regressions.append(f'{titre} : {a["lignes"]} ligne(s) avant, aucune après')
        elif not a['lignes'] and not p['lignes']:
            vides.append(titre)
        if p and not p['erreur']:
            renommages_appliques += [f'{titre} : {c} → {renommages[c]}' for c in a['colonnes'] if c in renommages and renommages[c] in p['colonnes']]
    return regressions, vides, renommages_appliques


def renommage(texte):
    ancienne, egal, nouvelle = texte.partition('=')
    if not (ancienne and egal and nouvelle):
        raise argparse.ArgumentTypeError(f'ANCIENNE=NOUVELLE attendu : {texte}')
    return ancienne, nouvelle


def lire(chemin):
    with open(chemin, encoding='utf-8') as fichier:
        return json.load(fichier)


if __name__ == '__main__':
    analyse = argparse.ArgumentParser()
    commandes = analyse.add_subparsers(dest='commande', required=True)
    commande_releve = commandes.add_parser('releve')
    commande_releve.add_argument('--base', required=True)
    commande_releve.add_argument('--depuis', required=True, help='début de période, ISO 8601 UTC')
    commande_releve.add_argument('--jusqu-a', required=True, help='fin de période, ISO 8601 UTC')
    commande_comparer = commandes.add_parser('comparer')
    commande_comparer.add_argument('avant')
    commande_comparer.add_argument('apres')
    commande_comparer.add_argument('--colonne-renommee', type=renommage, action='append', default=[], metavar='ANCIENNE=NOUVELLE',
                                   help='colonne renommée entre les deux relevés, répétable')
    arguments = analyse.parse_args()
    if arguments.commande == 'releve':
        resultat = releve(arguments.base, arguments.depuis, arguments.jusqu_a)
        json.dump(resultat, sys.stdout, ensure_ascii=False, indent=1)
        print()
        en_erreur = sum(1 for panneau in resultat.values() if panneau['erreur'])
        if en_erreur:
            print(f'ATTENTION : {en_erreur} panneau(x) sur {len(resultat)} en erreur dans ce relevé', file=sys.stderr)
        sys.exit(0)
    regressions, vides, renommages_appliques = comparer(lire(arguments.avant), lire(arguments.apres), dict(arguments.colonne_renommee))
    for renommage_applique in renommages_appliques:
        print(f'colonne renommée : {renommage_applique}')
    for titre in vides:
        print(f'vide des deux côtés : {titre}')
    for regression in regressions:
        print(f'RÉGRESSION {regression}')
    print(f'{len(regressions)} régression(s), {len(vides)} panneau(x) vide(s) des deux côtés')
    sys.exit(1 if regressions else 0)
