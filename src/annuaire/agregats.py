"""Table d'agrégats par département, calculée dans la base.

La table `agregat_departement` est *dérivée* de `etablissement` : elle se
reconstruit entièrement à chaque calcul, dans une seule transaction. Un lecteur
voit donc soit l'ancienne version complète, soit la nouvelle, jamais un mélange.
Recalculer sur la même table de détail donne les mêmes chiffres : l'opération
est rejouable.

Définitions (une seule, partagée avec la ligne de commande et la web app) :

- `etablissements` : toutes les fiches en base pour le département ;
- `ouverts` : celles dont l'état vaut OUVERT ;
- `publics`, `prives`, `statut_inconnu` : parmi les ouverts ;
- `part_public_pct` : publics / (publics + privés), en %, sur les statuts
  connus ; vide (NULL) s'il n'y a aucun statut connu.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

import sqlalchemy as sa

from annuaire.analyse import part_public_comptes
from annuaire.base import etablissement, metadonnees

journal = logging.getLogger(__name__)

agregat_departement = sa.Table(
    "agregat_departement",
    metadonnees,
    sa.Column("code_departement", sa.String(3), primary_key=True),
    sa.Column("departement", sa.Text),
    sa.Column("region", sa.Text),
    sa.Column("etablissements", sa.Integer, nullable=False),
    sa.Column("ouverts", sa.Integer, nullable=False),
    sa.Column("publics", sa.Integer, nullable=False),
    sa.Column("prives", sa.Integer, nullable=False),
    sa.Column("statut_inconnu", sa.Integer, nullable=False),
    sa.Column("part_public_pct", sa.Float),
    sa.Column("calcule_le", sa.DateTime(timezone=True), nullable=False),
    sa.Column("execution", sa.String(32), nullable=False),
)


class AgregatsIncoherents(RuntimeError):
    """Les agrégats ne retombent pas sur le nombre de lignes de la table."""


@dataclass
class BilanAgregats:
    """Ce qu'a produit un calcul d'agrégats."""

    departements: int
    etablissements: int
    ouverts: int
    part_public_pct: float | None


def _compter(condition: sa.ColumnElement[bool]) -> sa.ColumnElement[int]:
    """Nombre de lignes du groupe qui vérifient la condition."""
    return sa.func.sum(sa.case((condition, 1), else_=0))


def requete_agregats() -> sa.Select[tuple[object, ...]]:
    """Le GROUP BY par département, calculé par la base."""
    e = etablissement.c
    ouvert = e.etat == "OUVERT"
    return (
        sa.select(
            e.code_departement,
            sa.func.max(e.departement).label("departement"),
            sa.func.max(e.region).label("region"),
            sa.func.count().label("etablissements"),
            _compter(ouvert).label("ouverts"),
            _compter(sa.and_(ouvert, e.statut == "Public")).label("publics"),
            _compter(sa.and_(ouvert, e.statut == "Privé")).label("prives"),
            _compter(sa.and_(ouvert, e.statut.is_(None))).label("statut_inconnu"),
        )
        .group_by(e.code_departement)
        .order_by(e.code_departement)
    )


def calculer_agregats(engine: sa.Engine, execution: str) -> BilanAgregats:
    """Reconstruit `agregat_departement` à partir de `etablissement`."""
    metadonnees.create_all(engine)
    calcule_le = datetime.now(UTC)
    with engine.begin() as connexion:  # tout ou rien
        groupes = connexion.execute(requete_agregats()).mappings().all()
        total = connexion.execute(
            sa.select(sa.func.count()).select_from(etablissement)
        ).scalar_one()

        lignes = []
        for groupe in groupes:
            ligne = {cle: groupe[cle] for cle in groupe.keys()}
            for cle in ("ouverts", "publics", "prives", "statut_inconnu"):
                ligne[cle] = int(ligne[cle] or 0)
            ligne["part_public_pct"] = part_public_comptes(
                ligne["publics"], ligne["prives"]
            )
            ligne["calcule_le"] = calcule_le
            ligne["execution"] = execution
            lignes.append(ligne)

        # Garde-fou : chaque fiche doit être comptée une fois, et une seule.
        somme = sum(int(ligne["etablissements"]) for ligne in lignes)
        if somme != total:
            raise AgregatsIncoherents(
                f"les départements totalisent {somme} établissements, "
                f"la table en contient {total}"
            )

        connexion.execute(agregat_departement.delete())
        if lignes:
            connexion.execute(agregat_departement.insert(), lignes)

    publics = sum(int(ligne["publics"]) for ligne in lignes)
    prives = sum(int(ligne["prives"]) for ligne in lignes)
    bilan = BilanAgregats(
        departements=len(lignes),
        etablissements=total,
        ouverts=sum(int(ligne["ouverts"]) for ligne in lignes),
        part_public_pct=part_public_comptes(publics, prives),
    )
    journal.info(
        "agrégats calculés",
        extra={
            "table": agregat_departement.name,
            "departements": bilan.departements,
            "etablissements": bilan.etablissements,
            "ouverts": bilan.ouverts,
            "part_public_pct": (
                None
                if bilan.part_public_pct is None
                else round(bilan.part_public_pct, 1)
            ),
        },
    )
    return bilan
