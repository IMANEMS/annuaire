"""Le modèle `Etablissement` : les cas limites, un test paramétré par cas."""

import pytest
from pydantic import ValidationError

from annuaire.modele import Etablissement


@pytest.mark.parametrize(
    ("code", "attendu"),
    [
        ("1", "001"),
        ("01", "001"),
        ("001", "001"),
        ("75", "075"),
        ("2A", "02A"),
        ("2B", "02B"),
        ("971", "971"),
        ("976", "976"),
    ],
)
def test_code_departement_normalise(brut, code, attendu):  # type: ignore[no-untyped-def]
    """Toutes les écritures d'un même département donnent le même code."""
    etablissement = Etablissement.depuis_brut(brut(code_departement=code))
    assert etablissement.code_departement == attendu


def test_code_departement_entier(brut):  # type: ignore[no-untyped-def]
    """Un code lu comme nombre (1) est normalisé AVANT le contrôle de type :
    c'est pour cela que le validateur est en mode="before"."""
    assert Etablissement.depuis_brut(brut(code_departement=1)).code_departement == "001"


def test_statut_absent_est_accepte(brut):  # type: ignore[no-untyped-def]
    """Décision métier : un établissement sans statut renseigné EXISTE.

    On le garde (statut = None) ; c'est à l'indicateur « part de public » de
    l'exclure de son calcul, explicitement. Le rejeter ferait disparaître 1 968
    établissements réels de tous les autres comptages (par département, etc.).
    """
    etablissement = Etablissement.depuis_brut(brut(statut_public_prive=None))
    assert etablissement.statut is None


def test_type_absent_est_refuse(brut):  # type: ignore[no-untyped-def]
    """Décision métier inverse : sans type, on ne sait pas CE QUE c'est.

    Le jeu contient aussi des services administratifs et des centres
    d'orientation : sans `type_etablissement`, impossible de dire si la ligne est
    un établissement scolaire. Elle est rejetée, et le rejet est compté avec son
    motif (250 lignes dans la source) au lieu de polluer les agrégats.
    """
    with pytest.raises(ValidationError):
        Etablissement.depuis_brut(brut(type_etablissement=None))


def test_statut_inconnu_reste_refuse(brut):  # type: ignore[no-untyped-def]
    """Accepter l'absence ne veut pas dire accepter n'importe quoi."""
    with pytest.raises(ValidationError):
        Etablissement.depuis_brut(brut(statut_public_prive="Inconnu"))
