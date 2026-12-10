# annuaire

[![CI](https://github.com/IMANEMS/annuaire/actions/workflows/ci.yml/badge.svg)](https://github.com/IMANEMS/annuaire/actions/workflows/ci.yml)

Pipeline de données sur l'**annuaire des établissements scolaires** de l'Éducation
nationale. Il récupère la totalité du jeu depuis l'API publique (près de
**68 500 établissements**), contrôle et nettoie les données, les stocke en **Parquet
partitionné** puis dans **PostgreSQL**, calcule des **agrégats par département**, et
les présente dans un **tableau de bord Streamlit**.

**▶ Tableau de bord en ligne : [annuaire-education.streamlit.app](https://annuaire-education.streamlit.app)**

```
 API data.education.gouv.fr
        │  pagination par département, réessais, débit limité
        ▼
 donnees/brut/dep=XXX.parquet      107 partitions, écriture atomique, reprise
        │  validation pydantic, dédoublonnage
        ├──────────────► donnees/etablissements_complet.csv
        │                donnees_app/etablissements.parquet ──► tableau de bord
        ▼
 PostgreSQL · table etablissement  upsert idempotent, une transaction par partition
        │  GROUP BY dans la base
        ▼
 PostgreSQL · table agregat_departement
```

## En chiffres

| | |
|---|---:|
| Lignes renvoyées par l'API (`total_count` du 10/11/2026) | 68 558 |
| Partitions (départements et collectivités d'outre-mer) | 107 |
| Établissements uniques (une ligne par UAI) | 68 473 |
| Fiches multiples écartées et tracées | 85 |
| Lignes écrites au second chargement | 0 |
| Part d'établissements publics (statut connu) | 80,8 % |

## Sommaire

- [Installation](#installation)
- [Utilisation](#utilisation)
- [Organisation du code](#organisation-du-code)
- [Ingestion depuis l'API](#ingestion-depuis-lapi)
- [Qualité des données](#qualité-des-données)
- [Base de données](#base-de-données)
- [Agrégats](#agrégats)
- [Tableau de bord](#tableau-de-bord)
- [Configuration et journalisation](#configuration-et-journalisation)
- [Tests et intégration continue](#tests-et-intégration-continue)
- [Performances](#performances)
- [Limites connues](#limites-connues)

## Installation

Prérequis : Python 3.12+, [uv](https://docs.astral.sh/uv/), et Docker pour la base
PostgreSQL.

```bash
git clone https://github.com/IMANEMS/annuaire.git
cd annuaire
uv sync                      # crée l'environnement, versions figées par uv.lock
cp .env.exemple .env         # configuration locale, jamais versionnée
docker compose up -d         # PostgreSQL 16, sur le port 5433
```

## Utilisation

```bash
# 1. Récupérer tout le jeu depuis l'API (reprend là où il s'était arrêté)
uv run python -m annuaire --sauvegarder

# 2. Charger en base puis calculer les agrégats (rejouable)
uv run python -m annuaire --charger

# 3. Explorer dans le navigateur
uv run streamlit run app.py
```

Autres commandes :

| Commande | Effet |
|---|---|
| `--agreger` | recalcule seulement la table `agregat_departement` |
| `--csv` | régénère, sans réseau, le CSV et la version publiée du tableau de bord |
| `--source partitions` | analyse les partitions (comptes, part du public, ouvertures par année) |
| `--source api -n 500` | analyse rapide des 500 premiers enregistrements de l'API |
| `--cle` | enquête sur les identifiants en double |
| `--mur` | mesure le plafond de pagination de l'API |
| `--injection` | compare une requête en f-string et une requête paramétrée |

`uv run python -m annuaire --help` liste toutes les options.

## Organisation du code

```
src/annuaire/
├── config.py      constantes, et réglages lus dans l'environnement (pydantic-settings)
├── modele.py      modèle pydantic d'un établissement : ce qui est valide ou non
├── lecture.py     lecteurs interchangeables : API, CSV, Parquet, partitions
├── ingestion.py   client API : réessais, débit, partitions, écriture atomique
├── nettoyage.py   dédoublonnage par UAI
├── analyse.py     agrégats en Python, et la définition de la part du public
├── base.py        schéma SQLAlchemy Core, chargement idempotent, empreinte
├── agregats.py    table d'agrégats par département, calculée dans la base
├── indicateurs.py indicateurs du tableau de bord (taux, répartitions)
├── journal.py     journalisation : identifiant d'exécution, format JSON
└── cli.py         ligne de commande
app.py             tableau de bord Streamlit (affichage seulement)
donnees_app/       version publiée des données, lue par le tableau de bord en ligne
bancs/             scripts de mesure (profilage, parallélisme)
tests/             tests pytest, sans réseau ni base à installer
```

Chaque lecteur expose la même méthode `lire()`. L'analyse ne dépend donc pas de la
source : on passe d'un CSV à l'API ou aux partitions sans toucher au calcul.

## Ingestion depuis l'API

Source : jeu *Annuaire de l'éducation* (`fr-en-annuaire-education`),
[data.education.gouv.fr](https://data.education.gouv.fr).

**Le plafond de pagination.** L'API refuse toute requête où `offset + limit` dépasse
10 000 : `offset=9900&limit=100` passe, `offset=9950&limit=100` renvoie un `400`. Une
pagination à plat ne lit donc que les 10 000 premières lignes sur 68 558.

**Le contournement : une partition par département.** Aucun département ne dépasse
10 000 établissements (le plus gros, le Nord, en compte 2 492). Chaque département est
lu séparément, avec un tri explicite (`order_by`) pour que les pages ne se recouvrent
pas d'une requête à l'autre.

**Robustesse :**

- **Réessais** (décorateur `@reessayer`) : attente qui double à chaque échec
  (0,5 · 1 · 2 · 4 s…), multipliée par un tirage aléatoire entre 0,5 et 1,5 pour
  désynchroniser les clients, et en-tête `Retry-After` respecté. Seuls les codes
  passagers sont réessayés (408, 425, 429, 500, 502, 503, 504). Un 400 ou un 404
  remonte aussitôt : réessayer ne le corrigerait pas.
- **Débit limité** (`Debit`) : 5 appels par seconde au plus.
- **Écriture atomique** : chaque partition est écrite dans `dep=XXX.parquet.partiel`,
  puis renommée. Une coupure en pleine écriture ne laisse jamais un fichier tronqué
  sous le nom définitif.
- **Reprise** : les partitions déjà présentes sont sautées. Relancer après une panne
  reprend où l'on s'était arrêté.
- **Garde-fou** : la somme des effectifs des partitions est comparée au `total_count`
  annoncé par l'API. S'ils diffèrent, l'ingestion s'arrête (`IngestionIncomplete`)
  plutôt que de livrer un jeu incomplet sans le dire.

## Qualité des données

**Validation.** Chaque enregistrement passe par le modèle pydantic `Etablissement`.
Un enregistrement invalide est rejeté et compté par motif, jamais ignoré en silence.
Un statut public/privé absent est accepté : il est inconnu, et il est exclu du calcul
de la part du public.

**Les doublons viennent de la source.** Sur 68 558 lignes, il n'y a que 68 473
identifiants (UAI) distincts : 78 UAI apparaissent plusieurs fois (163 lignes). Ce
n'est pas un défaut du découpage :

- les 78 UAI ont toutes leurs copies **dans la même partition**. Les partitions étant
  disjointes par construction, notre découpage n'a rien recopié ;
- les copies **ne sont pas identiques** : ce sont des sites distincts sous un même UAI
  (par exemple un CIO et son antenne, avec deux adresses) ;
- les 163 lignes portent toutes `multi_uai = 1`, et ce sont les seules : la source
  signale elle-même ces établissements.

**Règle de dédoublonnage** (`nettoyage.dedoublonner`) : une ligne par UAI. On garde la
fiche **la plus complète** (le plus de champs renseignés), puis, à égalité, la première
selon `fiche_onisep`. La règle est déterministe : deux exécutions gardent les mêmes
fiches. Les 85 fiches écartées sont écrites dans `donnees/ecartees.csv` et résumées par
une ligne d'avertissement dans le journal.

## Base de données

**Schéma** (`base.py`, SQLAlchemy Core). La table `etablissement` reprend 20 colonnes
choisies parmi les 71 de la source, avec une correspondance explicite (nom en base →
nom dans la source). Deux colonnes viennent du pipeline : `charge_le` et `execution`.
La clé primaire est l'UAI (`identifiant`).

**Chargement idempotent.** Rejouer le chargement ne doit rien changer :

```sql
INSERT INTO etablissement (...) VALUES (...)
ON CONFLICT (identifiant) DO UPDATE SET ...
WHERE etablissement.nom IS DISTINCT FROM excluded.nom OR ...
RETURNING identifiant;
```

- une ligne n'est réécrite que si une valeur a réellement changé. `IS DISTINCT FROM`
  plutôt que `<>`, car `NULL <> 'Public'` ne vaut pas vrai ;
- le nombre de lignes écrites est **mesuré** par `RETURNING`, car `rowcount` n'est
  pas fiable avec `ON CONFLICT` ;
- aucun `DELETE` ni `TRUNCATE` préalable.

Mesuré sur PostgreSQL 16 avec les données réelles :

| Passage | Lues | Écartées | Écrites | En base | Empreinte SHA-256 de la table |
|---|---:|---:|---:|---:|---|
| 1 | 68 558 | 85 | 68 473 | 68 473 | `3425ee4ba639625f…` |
| 2 | 68 558 | 85 | **0** | 68 473 | `3425ee4ba639625f…` |

La table est identique cellule par cellule après le second passage.

**Par lots, une transaction par partition.** Les lignes sont envoyées par lots de
2 000 : PostgreSQL accepte au plus 65 535 paramètres par instruction, soit 2 978 lignes
de 22 colonnes. Le pipeline vérifie la taille du lot avant d'écrire. Chaque partition a
sa propre transaction : si le chargement échoue au 59ᵉ département, les 58 précédents
restent validés et la reprise ne repart pas de zéro.

**Requêtes paramétrées.** Avec `code = "059' OR '1'='1"`, une requête construite en
f-string renvoie toute la table (68 473 lignes). La même requête avec un paramètre lié
(`:code`) en renvoie 0 : la valeur est traitée comme une donnée, jamais comme du SQL.
Le projet n'utilise que des paramètres liés ; la version vulnérable n'existe que pour
la démonstration (`--injection`).

## Agrégats

La table `agregat_departement` contient une ligne par département. Elle est **dérivée**
de `etablissement` : `--charger` la recalcule après chaque chargement, et `--agreger`
la recalcule seule.

| Colonne | Définition |
|---|---|
| `code_departement` | code du département (clé primaire) |
| `departement`, `region` | libellés |
| `etablissements` | nombre de fiches en base |
| `ouverts` | parmi elles, celles dont l'état vaut `OUVERT` |
| `publics`, `prives` | parmi les ouverts, selon le statut |
| `statut_inconnu` | parmi les ouverts, statut absent dans la source |
| `part_public_pct` | `publics / (publics + prives) × 100`. `NULL` si aucun statut n'est connu |
| `calcule_le`, `execution` | quand et par quelle exécution la ligne a été calculée |

**Choix de conception :**

- **Une seule définition de la part du public** (`analyse.part_public_comptes`),
  utilisée par la table, la ligne de commande et le tableau de bord. Un statut inconnu sort
  du dénominateur : 2 publics, 1 privé et 1 inconnu donnent 66,7 %, pas 50 %.
- **Calcul dans la base** : le `GROUP BY` est exécuté par PostgreSQL, et seules les
  107 lignes de résultat transitent par Python.
- **Reconstruction complète dans une seule transaction** : un lecteur voit soit
  l'ancienne table entière, soit la nouvelle, jamais un mélange. Un département qui
  disparaît du détail disparaît aussi des agrégats.
- **Garde-fou** : la somme de `etablissements` sur tous les départements doit égaler
  le nombre de lignes de `etablissement`. Sinon, le calcul s'arrête
  (`AgregatsIncoherents`) et l'ancienne table reste en place.

**Résultats** (données du 10/11/2026) : 107 départements, 68 473 établissements, tous
ouverts. Le jeu publié ne contient que des établissements ouverts. Le statut est
inconnu pour 1 968 d'entre eux. La part du public est de **80,8 %** au niveau national.

| Département | Établissements | Publics | Privés | Statut inconnu | Part du public |
|---|---:|---:|---:|---:|---:|
| 059 Nord | 2 492 | 1 925 | 500 | 67 | 79,4 % |
| 013 Bouches-du-Rhône | 1 819 | 1 391 | 343 | 85 | 80,2 % |
| 062 Pas-de-Calais | 1 663 | 1 425 | 200 | 38 | 87,7 % |
| 069 Rhône | 1 543 | 1 080 | 423 | 40 | 71,9 % |
| 077 Seine-et-Marne | 1 484 | 1 323 | 127 | 34 | 91,2 % |

Les parts du public les plus basses de métropole sont celles du Morbihan et de la
Vendée (52,2 %), où l'enseignement privé est historiquement très présent.

Exemples de requêtes :

```sql
-- Les 10 départements où le privé pèse le plus
SELECT code_departement, departement, ouverts, part_public_pct
FROM agregat_departement
WHERE part_public_pct IS NOT NULL
ORDER BY part_public_pct
LIMIT 10;

-- Totaux par région
SELECT region, sum(ouverts) AS ouverts,
       round(100.0 * sum(publics) / nullif(sum(publics) + sum(prives), 0), 1)
         AS part_public_pct
FROM agregat_departement
GROUP BY region
ORDER BY ouverts DESC;
```

## Tableau de bord

```bash
uv run streamlit run app.py
```

En ligne : **[annuaire-education.streamlit.app](https://annuaire-education.streamlit.app)**

**Six indicateurs clés**, recalculés à chaque filtre :

| Indicateur | Définition |
|---|---|
| Établissements | établissements ouverts dans la sélection |
| Part du public | public / (public + privé), statuts connus |
| Éducation prioritaire | part des écoles et collèges classés REP ou REP+ |
| Restauration | part des établissements avec cantine |
| Internat | part des établissements avec hébergement |
| Accueil ULIS | part des établissements avec une unité pour élèves handicapés |

Chaque taux est calculé **parmi les établissements dont l'information est
renseignée** : une case vide n'est ni un oui ni un non. Les calculs sont dans
`annuaire.indicateurs`, couverts par des tests, et `app.py` ne fait que l'affichage.

**Cinq onglets :**

- **Vue d'ensemble** : établissements par type et par statut, part du public,
  ouvertures par année depuis 2000, et le privé par type de contrat ;
- **Carte** : chaque établissement, coloré selon son statut. La vue se cadre sur la
  métropole quand elle domine la sélection ;
- **Territoires** : part du public par région (avec la moyenne en repère), les
  15 départements les mieux dotés, et un tableau comparatif de tous les départements ;
- **Offre de formation** : services (restauration, internat, ULIS, SEGPA, GRETA,
  apprentissage), voies et options des lycées, sections spécifiques ;
- **Annuaire** : la liste filtrée, exportable en CSV.

**Filtres** : recherche par nom, commune ou UAI, région, département, type, statut,
éducation prioritaire et services.

**Données.** En local, le tableau de bord lit `donnees/etablissements_complet.csv`.
Ce dossier n'est pas versionné : en ligne, il lit donc
`donnees_app/etablissements.parquet`, une version publiée limitée aux 39 colonnes
utiles (4,5 Mo en zstd), régénérée par `--csv`.

**Quelques constats** (données du 10/11/2026) :

- 80,8 % des établissements sont publics. La part du public descend à 58,6 % en
  Bretagne et 61,8 % dans les Pays de la Loire, et à 61,7 % à Paris.
- 13,3 % des écoles et collèges relèvent de l'éducation prioritaire. La
  Seine-Saint-Denis est à 52,2 %.
- 3 461 établissements privés sont hors contrat : l'État n'y rémunère pas les
  enseignants.

## Configuration et journalisation

**Configuration hors du code.** Les réglages propres à une machine sont lus dans
l'environnement ou dans `.env` (variables `ANNUAIRE_*`, voir `.env.exemple`) et
validés par pydantic-settings. Sans URL de base, ou avec un lot invalide, le programme
refuse de démarrer avec un message clair (code retour 2). Aucune URL, aucun mot de
passe dans `src/`, et un test le vérifie. `.env` est ignoré par Git.

| Variable | Rôle | Défaut |
|---|---|---|
| `ANNUAIRE_BASE_URL` | URL de connexion PostgreSQL | obligatoire |
| `ANNUAIRE_SOURCE` | dossier des partitions | `donnees/brut` |
| `ANNUAIRE_LOT` | lignes par instruction `INSERT` | `2000` |
| `ANNUAIRE_NIVEAU_JOURNAL` | `DEBUG`, `INFO`, `WARNING` ou `ERROR` | `INFO` |
| `ANNUAIRE_JOURNAL_JSON` | journal en JSON, une ligne par évènement | `false` |

**Journal.** Aucun `print` dans `src/` (vérifié par un test). Chaque exécution reçoit
un identifiant, posé par un `logging.Filter` sur le gestionnaire : il apparaît sur
**toutes** les lignes, y compris celles des bibliothèques, et il est écrit dans la
colonne `execution` de la base. Le contexte passe par `extra={...}` (une ligne par
partition, avec ses comptes et sa durée). Le mot de passe de l'URL n'apparaît jamais :
il est remplacé par `***`.

## Tests et intégration continue

```bash
uv run ruff check src tests && uv run ruff format --check src tests
uv run mypy src                      # typage strict
uv run pytest --cov=annuaire         # 73 tests
```

Les tests tournent sans réseau et sans base à installer :

- l'API est simulée (`httpx.MockTransport`, faux `requests.get`) pour tester les
  réessais, le débit, la pagination et la reprise ;
- la base est un fichier SQLite temporaire, qui accepte le même
  `ON CONFLICT … WHERE … RETURNING` que PostgreSQL ;
- des fabriques pytest (`tests/conftest.py`) construisent des enregistrements valides,
  et `parametrize` couvre les cas limites (codes de département, statut absent).

À chaque `push` sur `main` et à chaque pull request, GitHub Actions
(`.github/workflows/ci.yml`) installe l'environnement exact de `uv.lock`, puis lance
ruff, mypy et pytest. Le badge en haut de cette page indique l'état de la dernière
exécution.

## Performances

Le détail des mesures et leur protocole sont dans [`MESURES.md`](MESURES.md). En
résumé :

**Formats de stockage** (jeu synthétique de 2 millions de lignes) :

| Format | Taille |
|---|---:|
| CSV | 212 Mo |
| Parquet zstd | 14 Mo (÷ 15) |
| Parquet zstd partitionné | 29 Mo |

Le partitionnement alourdit le stockage : chaque fichier a ses propres métadonnées et
compresse moins de lignes à la fois. Il ne sert pas à gagner de la place, mais à
**lire moins** : une requête sur un département n'ouvre que son fichier.

**Quatre façons de compter les établissements ouverts**, même résultat (1 940 295) :

| Approche | Durée | Pic mémoire |
|---|---:|---:|
| pandas, boucle `iloc` | 50,7 s | 1 032 Mio |
| pandas, `apply(axis=1)` | 5,4 s | 2 205 Mio |
| pandas, `usecols` + `category` + vectorisé | 0,9 s | 166 Mio |
| Polars, évaluation différée sur Parquet | 0,3 s | 102 Mio |

L'écart vient surtout de la boucle Python, ligne par ligne, remplacée par des
opérations sur des colonnes entières, et de la lecture des seules colonnes utiles.

**Chargement du CSV complet.** Le profilage a montré que le temps partait dans le
découpage du texte et la construction de dictionnaires de 70 clés, pas dans la
validation pydantic (9 %). Ne lire que les 11 colonnes utiles a réduit le chargement
de **37 %** (0,542 s → 0,344 s).

**Parallélisme.** Les threads accélèrent les attentes réseau (4,06 s → 0,26 s), mais
pas le calcul Python, à cause du GIL. Les processus gagnent un peu sur un calcul lourd
(1,51 s → 1,12 s), mais ralentissent un travail court (0,10 s → 0,92 s) : envoyer les
données aux processus coûte alors plus cher que le calcul lui-même.

## Limites connues

- Le jeu publié ne contient que des établissements ouverts : la colonne `ouverts` des
  agrégats égale aujourd'hui `etablissements`. Elle est gardée pour le jour où la
  source inclurait les fermetures.
- Une ligne par UAI : pour les 78 établissements à plusieurs sites, seule la fiche la
  plus complète est en base. Les autres sont conservées dans `donnees/ecartees.csv`.
- Le tableau de bord lit un fichier et non la base : il fonctionne sans PostgreSQL,
  mais il reflète le dernier export. En ligne, il montre la version publiée dans
  `donnees_app/`, mise à jour à chaque `--csv` suivi d'un commit.
- La base PostgreSQL tourne dans Docker avec un mot de passe de développement local,
  qui n'est pas destiné à la production.
