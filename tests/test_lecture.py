"""`LecteurApi` sans réseau : `requests.get` est remplacé par un faux."""

from typing import Any

import pytest
import requests

from annuaire import lecture
from annuaire.config import TIMEOUT_SECONDES
from annuaire.lecture import LecteurApi

# Domaine en .invalide : si un vrai appel partait, il échouerait. C'est la preuve
# que la simulation tient.
URL_FACTICE = "https://api.exemple.invalide/records"


class FausseReponse:
    def __init__(self, resultats: list[dict[str, Any]], statut: int = 200) -> None:
        self.resultats = resultats
        self.status_code = statut

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Server Error")

    def json(self) -> dict[str, Any]:
        return {"results": self.resultats}


@pytest.fixture
def faux_get(monkeypatch):  # type: ignore[no-untyped-def]
    """Installe un faux `requests.get` qui sert des pages et note chaque appel."""
    appels: list[dict[str, Any]] = []
    pages: list[FausseReponse] = []

    def get(url: str, **kwargs: Any) -> FausseReponse:
        appels.append({"url": url, **kwargs})
        if not pages:
            raise AssertionError("appel de trop : la lecture aurait dû s'arrêter")
        return pages.pop(0)

    monkeypatch.setattr(lecture, "API_URL", URL_FACTICE)
    monkeypatch.setattr(lecture.requests, "get", get)
    return pages, appels


def lignes(n: int, debut: int = 0) -> list[dict[str, Any]]:
    return [
        {"identifiant_de_l_etablissement": f"{i:07d}A"} for i in range(debut, debut + n)
    ]


def test_une_page_est_rendue_telle_quelle(faux_get):  # type: ignore[no-untyped-def]
    pages, _ = faux_get
    page = lignes(3)
    pages.append(FausseReponse(page))
    assert list(LecteurApi(3).lire()) == page


def test_le_timeout_est_toujours_passe(faux_get):  # type: ignore[no-untyped-def]
    pages, appels = faux_get
    pages.extend([FausseReponse(lignes(100)), FausseReponse(lignes(50, 100))])
    list(LecteurApi(150).lire())
    assert appels, "aucun appel"
    assert all(appel.get("timeout") == TIMEOUT_SECONDES for appel in appels)
    assert all(appel["url"] == URL_FACTICE for appel in appels)


def test_un_500_leve(faux_get):  # type: ignore[no-untyped-def]
    pages, _ = faux_get
    pages.append(FausseReponse([], statut=500))
    with pytest.raises(requests.HTTPError):
        list(LecteurApi(10).lire())


def test_pagine_et_s_arrete_apres_une_page_courte(faux_get):  # type: ignore[no-untyped-def]
    """Deux pages pleines, puis une courte : 3 appels, pas un de plus."""
    pages, appels = faux_get
    pages.extend(
        [
            FausseReponse(lignes(100)),
            FausseReponse(lignes(100, 100)),
            FausseReponse(lignes(37, 200)),
        ]
    )
    resultat = list(LecteurApi(1_000).lire())
    assert len(resultat) == 237
    assert len(appels) == 3
    assert [a["params"]["offset"] for a in appels] == [0, 100, 200]


# --- Séance 7 · étape 7 : ne lire que les colonnes utiles -----------------------------


def test_lecteur_csv_restreint_aux_colonnes_demandees(tmp_path):  # type: ignore[no-untyped-def]
    from annuaire.lecture import LecteurCsv

    chemin = tmp_path / "e.csv"
    chemin.write_text("a,b,c\n1,,3\n", encoding="utf-8")
    assert list(LecteurCsv(chemin).lire()) == [{"a": "1", "b": None, "c": "3"}]
    assert list(LecteurCsv(chemin, colonnes=["c", "b"]).lire()) == [
        {"c": "3", "b": None}
    ]


def test_lecteur_csv_refuse_une_colonne_absente(tmp_path):  # type: ignore[no-untyped-def]
    from annuaire.lecture import LecteurCsv

    chemin = tmp_path / "e.csv"
    chemin.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="zzz"):
        list(LecteurCsv(chemin, colonnes=["a", "zzz"]).lire())
