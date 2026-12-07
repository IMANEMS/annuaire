"""Séance 7 · étape 8 : paralléliser aide-t-il ? Ça dépend du travail.

Trois travaux, chacun exécuté trois fois : en séquentiel, avec des fils
(threads), avec des processus. Chaque fois, on vérifie par `assert` que les trois
voies donnent le MÊME résultat : un banc qui compare des résultats différents ne
compare rien.

    uv run python bancs/comparer_parallelisme.py [chemin.csv]
"""

import math
import os
import sys
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import Executor, ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from annuaire.lecture import LecteurCsv
from annuaire.modele import CORRESPONDANCE, Etablissement

CHEMIN = Path(
    sys.argv[1] if len(sys.argv) > 1 else "donnees/etablissements_complet.csv"
)
COEURS = os.cpu_count() or 4
ATTENTES = 16
PAUSE_S = 0.25  # une « requête réseau » simulée
POINTS_PAR_DEPARTEMENT = 300  # le diamètre est en O(n²) : on plafonne

Point = tuple[float, float]


# --- Les trois travaux (au niveau du module : les processus doivent les importer) --


def attente_reseau(i: int) -> int:
    """A : le processeur ne fait rien, il attend une réponse."""
    time.sleep(PAUSE_S)
    return i * i


def distance_km(a: Point, b: Point) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371 * math.asin(math.sqrt(h))


def diametre(points: Sequence[Point]) -> float:
    """B : du calcul Python pur, sans aucune attente. Plus grande distance entre
    deux établissements d'un même département."""
    meilleur = 0.0
    for i, a in enumerate(points):
        for b in points[i + 1 :]:
            meilleur = max(meilleur, distance_km(a, b))
    return round(meilleur, 3)


def valider_paquet(paquet: Sequence[dict[str, Any]]) -> int:
    """C : la validation complète, découpée en paquets."""
    valides = 0
    for brut in paquet:
        try:
            Etablissement.depuis_brut(brut)
            valides += 1
        except ValidationError:
            pass
    return valides


# --- Le banc -----------------------------------------------------------------------


class Sequentiel:
    """Même interface qu'un exécuteur, sans aucun parallélisme."""

    def map(self, fonction: Callable[[Any], Any], entrees: Iterable[Any]) -> Any:
        return map(fonction, entrees)

    def __enter__(self) -> "Sequentiel":
        return self

    def __exit__(self, *_: object) -> None:
        return None


def mesurer(
    fabrique: Callable[[], Executor | Sequentiel],
    fonction: Callable[[Any], Any],
    entrees: Sequence[Any],
) -> tuple[float, list[Any]]:
    debut = time.perf_counter()  # création des fils/processus comprise : elle compte
    with fabrique() as executeur:
        resultat = list(executeur.map(fonction, entrees))
    return time.perf_counter() - debut, resultat


def charger() -> tuple[dict[str, list[Point]], list[list[dict[str, Any]]]]:
    colonnes = list(dict.fromkeys([*CORRESPONDANCE, "latitude", "longitude"]))
    lignes = list(LecteurCsv(CHEMIN, colonnes=colonnes).lire())

    par_dep: dict[str, list[Point]] = defaultdict(list)
    for ligne in sorted(lignes, key=lambda x: x["identifiant_de_l_etablissement"]):
        if ligne["latitude"] and ligne["longitude"] and ligne["code_departement"]:
            points = par_dep[ligne["code_departement"]]
            if len(points) < POINTS_PAR_DEPARTEMENT:
                points.append((float(ligne["latitude"]), float(ligne["longitude"])))

    taille = math.ceil(len(lignes) / COEURS)
    paquets = [lignes[i : i + taille] for i in range(0, len(lignes), taille)]
    return dict(sorted(par_dep.items())), paquets


def main() -> None:
    par_dep, paquets = charger()
    travaux: list[tuple[str, Callable[[Any], Any], Sequence[Any]]] = [
        (
            f"A — {ATTENTES} attentes réseau de {PAUSE_S} s",
            attente_reseau,
            list(range(ATTENTES)),
        ),
        (
            f"B — diamètre de {len(par_dep)} départements (calcul pur)",
            diametre,
            list(par_dep.values()),
        ),
        (f"C — validation de {sum(map(len, paquets))} lignes", valider_paquet, paquets),
    ]
    voies: list[tuple[str, Callable[[], Executor | Sequentiel]]] = [
        ("séquentiel", Sequentiel),
        ("fils", lambda: ThreadPoolExecutor(max_workers=max(ATTENTES, COEURS))),
        ("processus", lambda: ProcessPoolExecutor(max_workers=COEURS)),
    ]

    print(f"# Banc de parallélisme — {COEURS} cœurs logiques\n")
    print("| Travail | Séquentiel | Fils | Processus | Gain fils | Gain processus |")
    print("|---|---:|---:|---:|---:|---:|")
    for nom, fonction, entrees in travaux:
        durees, resultats = [], []
        for _, fabrique in voies:
            duree, resultat = mesurer(fabrique, fonction, entrees)
            durees.append(duree)
            resultats.append(resultat)
        assert resultats[0] == resultats[1] == resultats[2], (
            f"{nom} : résultats différents"
        )
        seq, fils, proc = durees
        print(
            f"| {nom} | {seq:.2f} s | {fils:.2f} s | {proc:.2f} s "
            f"| × {seq / fils:.1f} | × {seq / proc:.1f} |"
        )
    print("\n(× > 1 : plus rapide que le séquentiel ; × < 1 : plus LENT.)")
    print("Les trois voies donnent le même résultat pour chaque travail (vérifié).")


if __name__ == "__main__":
    main()
