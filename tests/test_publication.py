"""La version publiée pour la web app en ligne."""

from pathlib import Path

import pandas as pd

from annuaire.config import COLONNES_APP
from annuaire.ingestion import publier_pour_app


def test_publication_garde_les_zeros_et_les_seules_colonnes_utiles(
    tmp_path: Path,
) -> None:
    ligne = {colonne: "x" for colonne in COLONNES_APP}
    ligne.update(code_postal="01500", code_departement="001", colonne_inutile="?")
    source = tmp_path / "complet.csv"
    pd.DataFrame([ligne]).to_csv(source, index=False)

    cible = tmp_path / "app" / "etablissements.parquet"
    assert publier_pour_app(source, cible) == 1

    publie = pd.read_parquet(cible)
    assert list(publie.columns) == COLONNES_APP
    assert publie.loc[0, "code_postal"] == "01500"
    assert publie.loc[0, "code_departement"] == "001"
    assert not cible.with_name(cible.name + ".partiel").exists()
