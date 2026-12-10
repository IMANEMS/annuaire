"""Tests de la table d'agrégats, sur SQLite (même SQL que PostgreSQL ici)."""

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from annuaire.agregats import (
    AgregatsIncoherents,
    agregat_departement,
    calculer_agregats,
)
from annuaire.analyse import part_public_comptes
from annuaire.base import etablissement, metadonnees


def fiche(identifiant: str, dep: str, etat: str, statut: str | None) -> dict[str, Any]:
    return {
        "identifiant": identifiant,
        "nom": f"Établissement {identifiant}",
        "code_departement": dep,
        "departement": f"Département {dep}",
        "region": "Région test",
        "etat": etat,
        "statut": statut,
        "multi_uai": False,
        "charge_le": datetime.now(UTC),
        "execution": "chargement",
    }


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[sa.Engine]:
    moteur = sa.create_engine(f"sqlite:///{tmp_path / 'base.db'}")
    metadonnees.create_all(moteur)
    with moteur.begin() as connexion:
        connexion.execute(
            etablissement.insert(),
            [
                fiche("0010001A", "001", "OUVERT", "Public"),
                fiche("0010002B", "001", "OUVERT", "Public"),
                fiche("0010003C", "001", "OUVERT", "Privé"),
                fiche("0010004D", "001", "OUVERT", None),
                fiche("0010005E", "001", "FERME", "Public"),
                fiche("0590001A", "059", "FERME", "Privé"),
            ],
        )
    yield moteur
    moteur.dispose()


def lire(engine: sa.Engine) -> dict[str, Any]:
    with engine.connect() as connexion:
        lignes = connexion.execute(sa.select(agregat_departement)).mappings().all()
    return {ligne["code_departement"]: dict(ligne) for ligne in lignes}


def test_comptes_par_departement(engine: sa.Engine) -> None:
    bilan = calculer_agregats(engine, "run1")
    ain = lire(engine)["001"]

    assert ain["etablissements"] == 5
    assert ain["ouverts"] == 4  # la fiche fermée ne compte pas
    assert (ain["publics"], ain["prives"], ain["statut_inconnu"]) == (2, 1, 1)
    # Statut inconnu hors du dénominateur : 2 / 3, pas 2 / 4.
    assert ain["part_public_pct"] == pytest.approx(66.67, abs=0.01)
    assert (bilan.departements, bilan.etablissements, bilan.ouverts) == (2, 6, 4)


def test_departement_sans_statut_connu_donne_null(engine: sa.Engine) -> None:
    calculer_agregats(engine, "run1")
    nord = lire(engine)["059"]
    assert nord["ouverts"] == 0
    assert nord["part_public_pct"] is None  # pas 0 % : on ne sait pas


def test_recalcul_rejouable(engine: sa.Engine) -> None:
    calculer_agregats(engine, "run1")
    premier = lire(engine)
    calculer_agregats(engine, "run2")
    second = lire(engine)

    sans_trace = {"calcule_le", "execution"}
    for code, ligne in premier.items():
        assert {k: v for k, v in ligne.items() if k not in sans_trace} == {
            k: v for k, v in second[code].items() if k not in sans_trace
        }
    assert {ligne["execution"] for ligne in second.values()} == {"run2"}


def test_suit_la_table_de_detail(engine: sa.Engine) -> None:
    calculer_agregats(engine, "run1")
    with engine.begin() as connexion:
        connexion.execute(
            etablissement.delete().where(etablissement.c.code_departement == "059")
        )
    calculer_agregats(engine, "run2")
    assert set(lire(engine)) == {"001"}  # le département disparu est retiré


def test_garde_fou_refuse_et_garde_l_ancienne_version(
    engine: sa.Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    calculer_agregats(engine, "run1")
    avant = lire(engine)

    from annuaire import agregats

    origine = agregats.requete_agregats
    # Simule un GROUP BY qui perd un département.
    monkeypatch.setattr(
        agregats,
        "requete_agregats",
        lambda: origine().where(etablissement.c.code_departement != "059"),
    )
    with pytest.raises(AgregatsIncoherents):
        calculer_agregats(engine, "run2")
    assert lire(engine) == avant  # transaction annulée : rien n'a bougé


@pytest.mark.parametrize(
    ("public", "prive", "attendu"),
    [(2, 1, 200 / 3), (0, 5, 0.0), (3, 0, 100.0), (0, 0, None)],
)
def test_part_public_comptes(public: int, prive: int, attendu: float | None) -> None:
    assert part_public_comptes(public, prive) == (
        attendu if attendu is None else pytest.approx(attendu)
    )
