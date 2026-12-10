"""Tests des indicateurs du tableau de bord."""

import pandas as pd
import pytest

from annuaire.indicateurs import (
    Taux,
    offre,
    ouvertures_par_annee,
    part_public,
    part_public_par,
    repartition_statut,
    taux,
    taux_education_prioritaire,
)


@pytest.fixture
def tableau() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "type_etablissement": ["Ecole", "Ecole", "Collège", "Lycée", "Lycée"],
            "statut_public_prive": ["Public", "Privé", "Public", "Public", None],
            "libelle_region": ["A", "A", "A", "B", "B"],
            "appartenance_education_prioritaire": ["REP", None, "REP+", None, None],
            # La source mélange "1.0" et "1" ; une case vide n'est ni oui ni non.
            "restauration": ["1.0", "0.0", "1", None, "1.0"],
            "hebergement": ["0.0", "0.0", None, "1", None],
            "date_ouverture": [
                "1965-09-01",
                "2020-09-01",
                "2022-09-01",
                "2022-01-15",
                None,
            ],
        }
    )


def test_taux_ignore_les_cases_vides(tableau: pd.DataFrame) -> None:
    t = taux(tableau["restauration"])
    assert (t.oui, t.renseignes) == (3, 4)  # 3 sur 4 renseignés, pas 3 sur 5
    assert t.pct == pytest.approx(75.0)


def test_taux_sans_information_vaut_none() -> None:
    assert Taux(oui=0, renseignes=0).pct is None
    assert taux(pd.Series([None, None])).renseignes == 0


def test_education_prioritaire_rapportee_aux_ecoles_et_colleges(
    tableau: pd.DataFrame,
) -> None:
    t = taux_education_prioritaire(tableau)
    assert (t.oui, t.renseignes) == (2, 3)  # les 2 lycées sont hors champ


def test_part_public_ignore_les_statuts_inconnus(tableau: pd.DataFrame) -> None:
    assert part_public(tableau) == pytest.approx(75.0)  # 3 / (3 + 1)


def test_part_public_par_region(tableau: pd.DataFrame) -> None:
    par_region = part_public_par(tableau, "libelle_region").set_index("libelle_region")
    assert par_region.loc["A", "part_public_pct"] == pytest.approx(200 / 3)
    assert par_region.loc["B", "part_public_pct"] == pytest.approx(100.0)
    assert par_region.loc["B", "etablissements"] == 2


def test_repartition_statut_compte_tout(tableau: pd.DataFrame) -> None:
    rep = repartition_statut(tableau, "type_etablissement")
    assert rep["etablissements"].sum() == len(tableau)
    assert set(rep["statut"]) == {"Public", "Privé", "Non renseigné"}


def test_offre_triee(tableau: pd.DataFrame) -> None:
    res = offre(tableau, {"Cantine": "restauration", "Internat": "hebergement"})
    assert res["offre"].tolist() == ["Cantine", "Internat"]
    assert res.loc[1, "pct"] == pytest.approx(100 / 3)


def test_ouvertures_avec_annees_vides(tableau: pd.DataFrame) -> None:
    res = ouvertures_par_annee(tableau, depuis=2020)
    assert res["annee"].tolist() == [2020, 2021, 2022]
    assert res["ouvertures"].tolist() == [1, 0, 2]
