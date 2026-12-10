"""Constantes du projet, et (TP 6) les réglages lus dans l'environnement.

Les constantes ci-dessous sont les mêmes pour tout le monde. Ce qui dépend
d'une machine (URL de la base, mot de passe) est dans `Reglages`, lu dans `.env`.
"""

from pathlib import Path
from typing import Literal

from pydantic import Field, PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

API_URL: str = (
    "https://data.education.gouv.fr/api/explore/v2.1/catalog/datasets/"
    "fr-en-annuaire-education/records"
)
TAILLE_PAGE: int = 100
NB_ENREGISTREMENTS_MAX: int = 3000
TIMEOUT_SECONDES: int = 30

COLONNES_RETENUES: list[str] = [
    "identifiant_de_l_etablissement",
    "nom_etablissement",
    "type_etablissement",
    "statut_public_prive",
    "code_postal",
    "nom_commune",
    "code_departement",
    "libelle_departement",
    "libelle_region",
    "etat",
    "date_ouverture",
]
COLONNE_DEPARTEMENT: str = "libelle_departement"
COLONNE_STATUT: str = "statut_public_prive"
COLONNE_ETAT: str = "etat"
COLONNE_DATE_OUVERTURE: str = "date_ouverture"

ETAT_OUVERT: str = "OUVERT"
STATUT_PUBLIC: str = "Public"
NB_DEPARTEMENTS_AFFICHES: int = 10
NB_ANNEES_AFFICHEES: int = 20

FICHIER_ECHANTILLON: Path = Path("echantillon_annuaire.json")
FICHIER_EXPORT: Path = Path("export_annuaire.csv")
FICHIER_CSV: Path = Path("donnees/etablissements.csv")
FICHIER_PARQUET: Path = Path("donnees/etablissements.parquet")


# TP 3 : sans tri, deux appels à l'API ne renvoient pas les mêmes enregistrements.
TRI_API: str = "identifiant_de_l_etablissement"
DOSSIER_DONNEES: Path = Path("donnees")


# TP 5 : lire les 68 563 établissements malgré le plafond de l'API.
PLAFOND_API: int = 10_000  # l'API refuse offset + limit > 10 000
DEBIT_PAR_SECONDE: float = 5.0
TENTATIVES: int = 5
ATTENTE_INITIALE: float = 0.5  # puis 1 s, 2 s, 4 s...
FACTEUR_ATTENTE: float = 2.0
ATTENTE_MAX: float = 30.0
# Pannes passagères : on réessaie. 400, 404... décrivent la requête : non.
CODES_REESSAYABLES: frozenset[int] = frozenset({408, 425, 429, 500, 502, 503, 504})
COLONNE_PARTITION: str = "code_departement"
COLONNE_IDENTIFIANT: str = "identifiant_de_l_etablissement"
DOSSIER_BRUT: Path = Path("donnees/brut")
# Export pour la web app : une ligne par établissement (UAI), sans doublon.
FICHIER_CSV_COMPLET: Path = Path("donnees/etablissements_complet.csv")
# Version publiée pour la web app en ligne : versionnée dans Git (contrairement à
# donnees/), en Parquet zstd, limitée aux colonnes que l'app affiche ou filtre.
FICHIER_APP: Path = Path("donnees_app/etablissements.parquet")
COLONNES_APP: list[str] = [
    "identifiant_de_l_etablissement",
    "nom_etablissement",
    "type_etablissement",
    "statut_public_prive",
    "etat",
    "nom_commune",
    "code_postal",
    "code_departement",
    "libelle_departement",
    "libelle_region",
    "adresse_1",
    "telephone",
    "mail",
    "web",
    "date_ouverture",
    "date_maj_ligne",
    "latitude",
    "longitude",
    "libelle_academie",
    "type_contrat_prive",
    "appartenance_education_prioritaire",
    "restauration",
    "hebergement",
    "ulis",
    "segpa",
    "apprentissage",
    "greta",
    "post_bac",
    "voie_generale",
    "voie_technologique",
    "voie_professionnelle",
    "lycee_des_metiers",
    "lycee_agricole",
    "section_sport",
    "section_europeenne",
    "section_internationale",
    "section_arts",
    "section_cinema",
    "section_theatre",
]
COLONNE_FICHE_ONISEP: str = "fiche_onisep"


# --- TP 6 : la configuration hors du code ------------------------------------------
# Les valeurs propres à une machine (URL, mot de passe...) ne sont jamais écrites
# ici : elles viennent de l'environnement ou du fichier `.env` (non versionné).


class ReglagesJournal(BaseSettings):
    """Réglages du journal : aucun n'est obligatoire."""

    model_config = SettingsConfigDict(
        env_prefix="ANNUAIRE_", env_file=".env", extra="ignore"
    )

    niveau_journal: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    journal_json: bool = False


class Reglages(ReglagesJournal):
    """Réglages du chargement en base. Sans `ANNUAIRE_BASE_URL`, refus de démarrer."""

    base_url: PostgresDsn
    source: Path = Path("donnees/brut")
    lot: int = Field(default=2_000, ge=1)
    ecartees: Path = Path("donnees/ecartees.csv")

    @property
    def url_connexion(self) -> str:
        """L'URL complète, mot de passe compris : pour se connecter, et rien d'autre."""
        return str(self.base_url)

    @property
    def url_journal(self) -> str:
        """L'URL sans le mot de passe : la seule qui va dans un journal."""
        return make_url(self.url_connexion).render_as_string(hide_password=True)
