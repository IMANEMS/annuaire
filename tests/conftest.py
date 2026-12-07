"""Les fixtures partagées par les tests : des fabriques, pas des données figées."""

from collections.abc import Callable, Iterator
from typing import Any

import pandas as pd
import pytest

# Un enregistrement de l'API, avec ses vrais noms de champs (ceux de la source).
SOCLE: dict[str, Any] = {
    "identifiant_de_l_etablissement": "0010001A",
    "nom_etablissement": "Collège Alpha",
    "type_etablissement": "Collège",
    "statut_public_prive": "Public",
    "code_departement": "001",
    "libelle_departement": "Ain",
    "libelle_region": "Auvergne-Rhône-Alpes",
    "etat": "OUVERT",
    "date_ouverture": "1965-05-01",
}


@pytest.fixture
def brut() -> Callable[..., dict[str, Any]]:
    """Fabrique un enregistrement de l'API qu'on déforme champ par champ."""

    def fabriquer(**ecrase: Any) -> dict[str, Any]:
        # Le garde-fou : `brut(nom="")` ajouterait une clé que personne ne lit,
        # laisserait `nom_etablissement` intact, et le test passerait sans rien
        # vérifier. Une clé inconnue de la source est donc refusée.
        inconnues = set(ecrase) - set(SOCLE)
        if inconnues:
            raise KeyError(f"clé(s) inconnue(s) de la source : {sorted(inconnues)}")
        return {**SOCLE, **ecrase}

    return fabriquer


@pytest.fixture
def tableau() -> Callable[..., pd.DataFrame]:
    """Fabrique un tableau : tant de Public, tant de Privé, tant sans statut."""

    def fabriquer(
        public: int = 0, prive: int = 0, sans_statut: int = 0
    ) -> pd.DataFrame:
        statuts = ["Public"] * public + ["Privé"] * prive + [None] * sans_statut
        return pd.DataFrame(
            {
                "identifiant_de_l_etablissement": [
                    f"{i:07d}A" for i in range(len(statuts))
                ],
                "statut_public_prive": statuts,
            }
        )

    return fabriquer


class LecteurListe:
    """Un lecteur en mémoire : `lire()` rend la liste qu'on lui a donnée."""

    def __init__(self, enregistrements: list[dict[str, Any]]) -> None:
        self.enregistrements = enregistrements

    def lire(self) -> Iterator[dict[str, Any]]:
        yield from self.enregistrements


@pytest.fixture
def lecteur_de() -> Callable[[list[dict[str, Any]]], LecteurListe]:
    """Fabrique un lecteur à partir d'une liste d'enregistrements."""
    return LecteurListe
