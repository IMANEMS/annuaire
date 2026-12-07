# Mesures

Mesuré le 7 décembre 2026 sur le Mac de développement (Apple Silicon, 10 cœurs
logiques, Python 3.12.14), sur `donnees/etablissements_complet.csv` :
**68 473 lignes × 70 colonnes**, le CSV dédoublonné produit au TP5.

Pour reproduire :

```bash
uv run python bancs/profiler_chargement.py
uv run python bancs/comparer_parallelisme.py
```

Protocole commun : chaque durée est le **minimum de trois passages** (`time.perf_counter`),
pas la moyenne — le minimum est la mesure la moins polluée par le reste de la machine.
Les chiffres absolus dépendent de la machine ; ce qui compte, ce sont les **rapports**.

## Où part le temps

On empile les étapes du chargement une par une et on chronomètre après chaque ajout ;
le coût propre d'une étape est la différence avec l'étape précédente.

| Étape | Coût propre | Part |
|---|---:|---:|
| Lire les octets du disque | 0,003 s | 0 % |
| Découper le CSV | 0,308 s | 45 % |
| Nommer les colonnes | 0,149 s | 22 % |
| Construire le dict de champs | 0,165 s | 24 % |
| Valider avec pydantic | 0,065 s | 9 % |
| **Total** | **0,690 s** | 100 % |

**Notre pari avant de lancer : ✍️ À COMPLÉTER (l'étape que vous pensiez la plus
chère, et si vous aviez raison).** Le résultat : la validation pydantic ne pèse que 9 %.
Le disque ne coûte rien (0 %) ; le temps part dans la manipulation du texte en Python
— découper le CSV, puis fabriquer à chaque ligne un dictionnaire de **70 clés**
(nommer + construire : 46 %), alors que le modèle n'en lit que 9.

Le profil `cProfile` (trié par `cumulative`, puis `tottime`) le confirme : en temps
propre, ce sont `csv.__next__` et la compréhension de dictionnaire de `LecteurCsv.lire`
qui arrivent en tête, devant `validate_python` de pydantic.

## Ce qu'on a optimisé

**Lire seulement les colonnes utiles** (`LecteurCsv(chemin, colonnes=...)`, utilisé par la
ligne de commande avec les 11 colonnes de `COLONNES_RETENUES`). L'ancien lecteur passait
par `csv.DictReader` et construisait les 70 clés de chaque ligne ; le nouveau lit avec
`csv.reader` et ne construit que les clés demandées, par position.

| Version | Durée du chargement complet (lecture + validation) |
|---|---:|
| Avant : `DictReader`, 70 colonnes par ligne | 0,542 s |
| Après : `csv.reader`, 11 colonnes utiles | 0,344 s |
| **Gain** | **− 37 % (× 1,6)** |

Protocole : `bancs/profiler_chargement.py`, même fichier, même machine, min de trois
passages pour chaque version ; le script vérifie par `assert` que les deux versions
valident **exactement le même nombre** d'établissements avant de comparer les durées.
Le comportement est couvert par deux tests (`tests/test_lecture.py`) : restriction aux
colonnes demandées, et refus explicite d'une colonne absente du fichier.

## Ce qu'on a décidé de NE PAS optimiser, et pourquoi

- **La validation pydantic (9 %).** Même en la rendant gratuite, le chargement ne
  gagnerait que 9 %. Elle porte nos règles métier (codes département, statut, état) : la
  contourner ou l'affaiblir pour si peu, c'est échanger la justesse contre du temps.
- **Le découpage du CSV (45 %).** C'est la plus grosse part, mais elle est déjà faite en
  C par le module `csv` de la bibliothèque standard. La réduire voudrait dire changer de
  format (Parquet, déjà utilisé pour les partitions du TP5) ou d'outil (Polars), pas
  réécrire du code : hors du périmètre de cette séance, et 0,3 s ne bloque personne.
- **La lecture du disque (0 %).** Rien à gagner.
- **Le parallélisme du chargement.** Le banc ci-dessous montre que paralléliser la
  validation complète la rend **10 fois plus lente** avec des processus : on garde le
  chargement séquentiel.
- **Le temps d'import (piste B).** Non mesuré ici ; la piste A, désignée par notre
  profil, suffisait pour une optimisation mesurée.

## Paralléliser : trois travaux, trois réponses

`bancs/comparer_parallelisme.py`, 10 cœurs logiques. Chaque travail est exécuté en
séquentiel, avec des fils et avec des processus ; le script vérifie par `assert` que les
trois voies donnent **le même résultat**.

| Travail | Séquentiel | Fils | Processus | Gain fils | Gain processus |
|---|---:|---:|---:|---:|---:|
| A — 16 attentes réseau de 0,25 s | 4,06 s | 0,26 s | 1,40 s | × 15,6 | × 2,9 |
| B — diamètre de 105 départements (calcul pur) | 1,51 s | 1,41 s | 1,12 s | × 1,1 | × 1,3 |
| C — validation de 68 473 lignes | 0,10 s | 0,09 s | 0,92 s | × 1,1 | **× 0,1** |

- **A, attente réseau** : pendant une attente, le fil relâche le verrou global (GIL) ;
  16 fils attendent en même temps → × 15,6. Les processus gagnent moins, parce qu'ils
  coûtent cher à démarrer.
- **B, calcul Python pur** : les fils ne gagnent rien, le GIL n'en laisse tourner qu'un
  à la fois. Les processus gagnent, mais peu (× 1,3) : le travail est court (1,5 s) et
  très inégal (un gros département attend les autres), et démarrer 10 interpréteurs a
  un coût.
- **C, petit travail** : **tout le monde perd**, les processus d'un facteur 10. Il faut
  sérialiser 68 473 dictionnaires pour les envoyer aux processus, et ce transfert coûte
  bien plus que la validation elle-même (0,1 s). C'est la mesure la plus utile de
  l'atelier : **en dessous d'une seconde de travail, on ne parallélise pas.**
