"""Indicateurs du tableau de bord, calculés sur un tableau d'établissements.

Règle commune : un taux se calcule **parmi les établissements pour lesquels
l'information est renseignée**. Une case vide n'est ni un oui ni un non : elle
sort du dénominateur, comme un statut inconnu sort du calcul de la part du
public. Chaque taux est donc accompagné du nombre d'établissements renseignés.
"""

from dataclasses import dataclass

import pandas as pd

from annuaire.analyse import part_public_comptes


@dataclass(frozen=True)
class Taux:
    """Une part, en %, avec ce qui a servi à la calculer."""

    oui: int
    renseignes: int

    @property
    def pct(self) -> float | None:
        return self.oui / self.renseignes * 100 if self.renseignes else None


def drapeau(serie: pd.Series) -> pd.Series:
    """Lit une colonne oui/non de la source ("1", "1.0", "0"...) : 1.0, 0.0 ou NaN."""
    return pd.to_numeric(serie, errors="coerce")


def taux(serie: pd.Series) -> Taux:
    """Part de « oui » parmi les valeurs renseignées d'une colonne oui/non."""
    valeurs = drapeau(serie).dropna()
    return Taux(oui=int((valeurs == 1).sum()), renseignes=len(valeurs))


def taux_education_prioritaire(df: pd.DataFrame) -> Taux:
    """Part des écoles et collèges en REP ou REP+.

    L'éducation prioritaire ne concerne que les écoles et les collèges :
    rapporter les REP à tous les établissements (lycées, services...) sous-
    estimerait la part.
    """
    concernes = df[df["type_etablissement"].isin(["Ecole", "Collège"])]
    rep = concernes["appartenance_education_prioritaire"].isin(["REP", "REP+"])
    return Taux(oui=int(rep.sum()), renseignes=len(concernes))


def part_public(df: pd.DataFrame) -> float | None:
    """Part du public parmi les statuts connus (définition unique du projet)."""
    statut = df["statut_public_prive"]
    return part_public_comptes(
        int((statut == "Public").sum()), int((statut == "Privé").sum())
    )


def repartition_statut(df: pd.DataFrame, colonne: str) -> pd.DataFrame:
    """Nombre d'établissements par valeur de `colonne` et par statut.

    Colonnes du résultat : `colonne`, `statut`, `etablissements`.
    """
    statut = df["statut_public_prive"].where(
        df["statut_public_prive"].isin(["Public", "Privé"]), "Non renseigné"
    )
    return (
        df.assign(statut=statut)
        .groupby([colonne, "statut"], observed=True)
        .size()
        .rename("etablissements")
        .reset_index()
    )


def part_public_par(df: pd.DataFrame, colonne: str) -> pd.DataFrame:
    """Part du public et nombre d'établissements pour chaque valeur de `colonne`."""
    statut = df["statut_public_prive"]
    groupes = (
        df.assign(
            public=(statut == "Public").astype(int),
            prive=(statut == "Privé").astype(int),
        )
        .groupby(colonne, observed=True)[["public", "prive"]]
        .sum()
    )
    groupes["etablissements"] = df.groupby(colonne, observed=True).size()
    connus = groupes["public"] + groupes["prive"]
    groupes["part_public_pct"] = (groupes["public"] / connus * 100).where(connus > 0)
    return groupes.reset_index()


def offre(df: pd.DataFrame, colonnes: dict[str, str]) -> pd.DataFrame:
    """Taux de « oui » pour plusieurs colonnes oui/non, prêt à tracer.

    `colonnes` associe un libellé à chaque colonne. Résultat : `offre`, `oui`,
    `renseignes`, `pct`, trié du plus fréquent au moins fréquent.
    """
    lignes = []
    for libelle, colonne in colonnes.items():
        t = taux(df[colonne])
        lignes.append(
            {"offre": libelle, "oui": t.oui, "renseignes": t.renseignes, "pct": t.pct}
        )
    return (
        pd.DataFrame(lignes, columns=["offre", "oui", "renseignes", "pct"])
        .sort_values("pct", ascending=False, na_position="last")
        .reset_index(drop=True)
    )


def ouvertures_par_annee(df: pd.DataFrame, depuis: int) -> pd.DataFrame:
    """Nombre d'ouvertures par année depuis `depuis` (années sans ouverture à 0)."""
    annees = pd.to_numeric(df["date_ouverture"].str[:4], errors="coerce").dropna()
    annees = annees[annees >= depuis].astype(int)
    if annees.empty:
        return pd.DataFrame({"annee": [], "ouvertures": []})
    comptes = annees.value_counts().reindex(
        range(depuis, int(annees.max()) + 1), fill_value=0
    )
    return pd.DataFrame({"annee": comptes.index, "ouvertures": comptes.to_numpy()})
