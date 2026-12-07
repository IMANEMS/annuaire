"""Séance 7 · étape 6 : où part le temps du chargement ?

On empile les étapes du chargement d'un CSV une par une, et on chronomètre après
chaque ajout. Le coût propre d'une étape = (jusqu'à elle) − (jusqu'à la précédente).
On garde le MIN de trois passages, pas la moyenne : le minimum est la mesure la
moins polluée par le reste de la machine.

Puis un profil cProfile du vrai code (`LecteurCsv` + `Etablissement.depuis_brut`).

    uv run python bancs/profiler_chargement.py [chemin.csv]
"""

import cProfile
import csv
import io
import pstats
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from annuaire.config import COLONNES_RETENUES
from annuaire.lecture import LecteurCsv
from annuaire.modele import CORRESPONDANCE, Etablissement

CHEMIN = Path(
    sys.argv[1] if len(sys.argv) > 1 else "donnees/etablissements_complet.csv"
)
PASSAGES = 3


# --- Les étapes, empilées ------------------------------------------------------------


def jusqua_lire(chemin: Path) -> Any:
    return chemin.read_bytes()


def jusqua_decouper(chemin: Path) -> Any:
    texte = jusqua_lire(chemin).decode("utf-8")
    return list(csv.reader(io.StringIO(texte, newline="")))


def jusqua_nommer(chemin: Path) -> Any:
    entete, *lignes = jusqua_decouper(chemin)
    return [dict(zip(entete, ligne, strict=True)) for ligne in lignes]


def jusqua_construire(chemin: Path) -> Any:
    # Comme LecteurCsv (l'absence s'écrit "" → None), puis la traduction de
    # Etablissement.depuis_brut vers les noms du modèle.
    lignes = [
        {c: v or None for c, v in ligne.items()} for ligne in jusqua_nommer(chemin)
    ]
    return [{m: b.get(s) for s, m in CORRESPONDANCE.items()} for b in lignes]


def jusqua_valider(chemin: Path) -> Any:
    valides = 0
    for champs in jusqua_construire(chemin):
        try:
            Etablissement.model_validate(champs)
            valides += 1
        except ValidationError:
            pass
    return valides


ETAPES: list[tuple[str, Callable[[Path], Any]]] = [
    ("Lire les octets du disque", jusqua_lire),
    ("Découper le CSV", jusqua_decouper),
    ("Nommer les colonnes", jusqua_nommer),
    ("Construire le dict de champs", jusqua_construire),
    ("Valider avec pydantic", jusqua_valider),
]


def chrono(fonction: Callable[[Path], Any]) -> float:
    meilleur = float("inf")
    for _ in range(PASSAGES):
        debut = time.perf_counter()
        fonction(CHEMIN)
        meilleur = min(meilleur, time.perf_counter() - debut)
    return meilleur


def chargement_reel() -> int:
    """Le vrai code du projet, de bout en bout."""
    valides = 0
    for brut in LecteurCsv(CHEMIN).lire():
        try:
            Etablissement.depuis_brut(brut)
            valides += 1
        except ValidationError:
            pass
    return valides


# --- Étape 7 : le gain, mesuré avant et après -----------------------------------------


def lire_avant(chemin: Path) -> Any:
    """L'ancien `LecteurCsv.lire()` : DictReader, les 70 colonnes à chaque ligne."""
    with chemin.open(encoding="utf-8", newline="") as fichier:
        for ligne in csv.DictReader(fichier):
            yield {cle: valeur or None for cle, valeur in ligne.items()}


def valider_tout(lignes: Any) -> int:
    valides = 0
    for brut in lignes:
        try:
            Etablissement.depuis_brut(brut)
            valides += 1
        except ValidationError:
            pass
    return valides


def avant(chemin: Path) -> int:
    return valider_tout(lire_avant(chemin))


def apres(chemin: Path) -> int:
    return valider_tout(LecteurCsv(chemin, colonnes=COLONNES_RETENUES).lire())


def main() -> None:
    lignes = sum(1 for _ in CHEMIN.open(encoding="utf-8")) - 1
    print(f"# Profil du chargement — {CHEMIN.name}, {lignes} lignes\n")
    print(f"Min de {PASSAGES} passages, étapes cumulées.\n")

    cumuls = [(nom, chrono(f)) for nom, f in ETAPES]
    total = cumuls[-1][1]
    print("| Étape | Coût propre | Part |")
    print("|---|---:|---:|")
    precedent = 0.0
    for nom, cumul in cumuls:
        propre = cumul - precedent
        print(f"| {nom} | {propre:.3f} s | {propre / total:.0%} |")
        precedent = cumul
    print(f"| **Total** | **{total:.3f} s** | 100 % |\n")

    print("## Étape 7 — avant / après (chargement complet : lecture + validation)\n")
    assert avant(CHEMIN) == apres(CHEMIN), "les deux versions ne valident pas pareil"
    t_avant, t_apres = chrono(avant), chrono(apres)
    print("| Version | Durée (min de 3) |")
    print("|---|---:|")
    print(f"| Avant : `DictReader`, 70 colonnes par ligne | {t_avant:.3f} s |")
    utiles = len(COLONNES_RETENUES)
    print(f"| Après : `csv.reader`, {utiles} colonnes utiles | {t_apres:.3f} s |")
    print(
        f"| **Gain** | **{1 - t_apres / t_avant:.0%}** (× {t_avant / t_apres:.1f}) |\n"
    )

    profil = cProfile.Profile()
    profil.enable()
    chargement_reel()
    profil.disable()
    for tri in ("cumulative", "tottime"):
        print(f"\n## cProfile — trié par `{tri}` (12 premières lignes)\n```")
        flux = io.StringIO()
        pstats.Stats(profil, stream=flux).strip_dirs().sort_stats(tri).print_stats(12)
        print("\n".join(flux.getvalue().splitlines()[4:]).strip())
        print("```")


if __name__ == "__main__":
    main()
