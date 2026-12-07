"""Les sources de données : un contrat, trois lecteurs."""

import csv
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, Protocol

import pandas as pd
import pyarrow.parquet as pq
import requests

from annuaire.config import API_URL, TAILLE_PAGE, TIMEOUT_SECONDES, TRI_API


class Lecteur(Protocol):
    """Tout objet qui sait faire `lire()` est un lecteur. Aucun héritage requis."""

    def lire(self) -> Iterator[dict[str, Any]]: ...


class LecteurCsv:
    """Lit un CSV ligne à ligne.

    `colonnes` (séance 7) : ne construire que les champs utiles. Le CSV complet en
    a 70, le modèle en lit 9 : construire 70 clés par ligne pour en jeter 61
    coûtait le tiers du chargement (voir MESURES.md).
    """

    def __init__(self, chemin: Path, colonnes: Sequence[str] | None = None) -> None:
        self.chemin = chemin
        self.colonnes = colonnes

    def lire(self) -> Iterator[dict[str, Any]]:
        with self.chemin.open(encoding="utf-8", newline="") as fichier:
            lecteur = csv.reader(fichier)
            entete = next(lecteur, [])
            noms = list(self.colonnes) if self.colonnes is not None else entete
            manquantes = [nom for nom in noms if nom not in entete]
            if manquantes:
                raise ValueError(
                    f"colonnes absentes de {self.chemin.name} : {manquantes}"
                )
            positions = [entete.index(nom) for nom in noms]
            for ligne in lecteur:
                # Le piège du CSV : l'absence s'y écrit "". On rétablit le None.
                yield {
                    nom: ligne[i] or None
                    for nom, i in zip(noms, positions, strict=True)
                }


class LecteurParquet:
    """Lit un Parquet par paquets, sans tout charger."""

    def __init__(self, chemin: Path) -> None:
        self.chemin = chemin

    def lire(self) -> Iterator[dict[str, Any]]:
        fichier = pq.ParquetFile(self.chemin)
        for paquet in fichier.iter_batches():
            yield from paquet.to_pylist()


class LecteurApi:
    """Interroge l'API page par page, triée pour être reproductible."""

    def __init__(self, nb_max: int) -> None:
        if nb_max <= 0:
            raise ValueError("nb_max doit être supérieur à zéro")
        self.nb_max = nb_max

    def lire(self) -> Iterator[dict[str, Any]]:
        for offset in range(0, self.nb_max, TAILLE_PAGE):
            limite = min(TAILLE_PAGE, self.nb_max - offset)
            parametres: dict[str, str | int] = {
                "limit": limite,
                "offset": offset,
                "order_by": TRI_API,
            }
            reponse = requests.get(API_URL, params=parametres, timeout=TIMEOUT_SECONDES)
            reponse.raise_for_status()
            resultats: list[dict[str, Any]] = reponse.json()["results"]
            yield from resultats
            if len(resultats) < limite:  # page courte : c'était la dernière
                return


class LecteurPartitions:
    """TP 5 : relit toutes les partitions `dep=*.parquet` sauvegardées."""

    def __init__(self, dossier: Path) -> None:
        self.dossier = dossier

    def lire(self) -> Iterator[dict[str, Any]]:
        for fichier in sorted(self.dossier.glob("dep=*.parquet")):
            yield from LecteurParquet(fichier).lire()


def charger_partitions(dossier: Path) -> pd.DataFrame:
    """Toutes les partitions dans un DataFrame, avec le fichier d'origine."""
    morceaux = []
    for fichier in sorted(dossier.glob("dep=*.parquet")):
        morceau = pd.read_parquet(fichier)
        morceau["_fichier"] = fichier.name
        morceaux.append(morceau)
    if not morceaux:
        raise FileNotFoundError(f"aucune partition dans {dossier}/")
    return pd.concat(morceaux, ignore_index=True)
