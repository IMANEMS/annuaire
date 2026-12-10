"""Tableau de bord de l'annuaire des établissements scolaires (Streamlit).

Lancer depuis le dossier `annuaire` :

    uv run streamlit run app.py

Les données viennent de `donnees/etablissements_complet.csv`, produit par
l'ingestion (`uv run python -m annuaire --sauvegarder`). Quand ce fichier est
absent, comme sur Streamlit Community Cloud, l'app lit la version publiée et
versionnée `donnees_app/etablissements.parquet` (`--csv` la régénère).

Les calculs sont dans `annuaire.indicateurs` (testés) ; ce fichier ne fait que
l'affichage.
"""

import importlib.util
import math
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import pydeck as pdk
import streamlit as st

# Le paquet `annuaire` est installé par `uv sync`. Au cas où l'hébergeur ne
# l'installerait pas, on le cherche directement dans src/.
if importlib.util.find_spec("annuaire") is None:
    sys.path.insert(0, str(Path(__file__).parent / "src"))

from annuaire.config import FICHIER_APP  # noqa: E402
from annuaire.indicateurs import (  # noqa: E402
    Taux,
    drapeau,
    offre,
    ouvertures_par_annee,
    part_public,
    part_public_par,
    repartition_statut,
    taux,
    taux_education_prioritaire,
)

RACINE = Path(__file__).parent
FICHIER_LOCAL = RACINE / "donnees" / "etablissements_complet.csv"
FICHIER_PUBLIE = RACINE / FICHIER_APP
FICHIER = FICHIER_LOCAL if FICHIER_LOCAL.exists() else FICHIER_PUBLIE

# Palette : une couleur par statut, partout (graphiques et carte).
COULEURS_STATUT = {"Public": "#1D4ED8", "Privé": "#F59E0B", "Non renseigné": "#94A3B8"}
ECHELLE_STATUT = alt.Scale(
    domain=list(COULEURS_STATUT), range=list(COULEURS_STATUT.values())
)
RGB_STATUT = {
    statut: [int(c[i : i + 2], 16) for i in (1, 3, 5)]
    for statut, c in COULEURS_STATUT.items()
}
BLEU = "#1D4ED8"
# Les nombres des axes à la française : 10 000 et non 10,000.
AXE_ENTIERS = alt.Axis(labelExpr="replace(format(datum.value, ',d'), /,/g, ' ')")

COLONNES_AFFICHEES = {
    "identifiant_de_l_etablissement": "UAI",
    "nom_etablissement": "Nom",
    "type_etablissement": "Type",
    "statut_public_prive": "Statut",
    "appartenance_education_prioritaire": "Éduc. prioritaire",
    "nom_commune": "Commune",
    "code_postal": "Code postal",
    "libelle_departement": "Département",
    "libelle_region": "Région",
    "adresse_1": "Adresse",
    "telephone": "Téléphone",
    "mail": "E-mail",
    "web": "Site web",
    "date_ouverture": "Ouverture",
}
SERVICES = {
    "Restauration": "restauration",
    "Internat": "hebergement",
    "ULIS (élèves handicapés)": "ulis",
    "SEGPA": "segpa",
    "GRETA (adultes)": "greta",
    "Apprentissage": "apprentissage",
}
LYCEES = {
    "Voie générale": "voie_generale",
    "Voie technologique": "voie_technologique",
    "Voie professionnelle": "voie_professionnelle",
    "Formations post-bac": "post_bac",
    "Lycée des métiers": "lycee_des_metiers",
    "Lycée agricole": "lycee_agricole",
}
SECTIONS = {
    "Sportive": "section_sport",
    "Européenne": "section_europeenne",
    "Arts": "section_arts",
    "Théâtre": "section_theatre",
    "Cinéma": "section_cinema",
    "Internationale": "section_internationale",
}
CONTRATS_PRIVE = {
    "CONTRAT D'ASSOCIATION TOUTES CLASSES": "Sous contrat d'association",
    "CONTRAT ASSOCIATION PARTIE DES CLASSES": "Sous contrat d'association",
    "CONTRAT SIMPLE TOUTES CLASSES": "Sous contrat simple",
    "C0NTRAT SIMPLE POUR PARTIE DES CLASSES": "Sous contrat simple",
    "CONTRAT TTES CLASSES SIMPLE+ASSOCIATION": "Sous contrat d'association",
    "CONTRAT PARTIE DES CLASSES SIMPLE+ASSOC": "Sous contrat d'association",
    "SOUS CONTRAT ETABLISSEMENT AGRICOLE": "Sous contrat (agricole)",
    "HORS CONTRAT": "Hors contrat",
}


# --- Mise en forme ----------------------------------------------------------------


def nombre(n: float) -> str:
    """68473 → « 68 473 »."""
    return f"{n:,.0f}".replace(",", " ")


def pourcent(valeur: float | None, decimales: int = 1) -> str:
    """80.756 → « 80,8 % » ; None → « – »."""
    if valeur is None or pd.isna(valeur):
        return "–"
    return f"{valeur:.{decimales}f}".replace(".", ",") + " %"


def sous_titre(t: Taux, quoi: str) -> str:
    return f"{nombre(t.oui)} {quoi} sur {nombre(t.renseignes)} renseignés"


def barres_horizontales(
    donnees: pd.DataFrame,
    categorie: str,
    valeur: str,
    titre_valeur: str,
    format_valeur: str = ",.0f",
    couleur: str = BLEU,
) -> alt.Chart:
    """Barres horizontales triées, avec la valeur écrite au bout de chaque barre."""
    ordre = donnees.sort_values(valeur, ascending=False)[categorie].tolist()
    base = alt.Chart(donnees).encode(
        y=alt.Y(
            f"{categorie}:N", sort=ordre, title=None, axis=alt.Axis(labelLimit=230)
        ),
        x=alt.X(
            f"{valeur}:Q",
            title=titre_valeur,
            axis=AXE_ENTIERS if format_valeur == ",.0f" else alt.Axis(),
        ),
        tooltip=[
            alt.Tooltip(f"{categorie}:N", title=" "),
            alt.Tooltip(f"{valeur}:Q", title=titre_valeur, format=format_valeur),
        ],
    )
    barres = base.mark_bar(color=couleur, cornerRadiusEnd=3)
    texte = (
        f"replace(format(datum['{valeur}'], ',d'), /,/g, ' ')"
        if format_valeur == ",.0f"
        else f"replace(format(datum['{valeur}'], '.1f'), '.', ',') + ' %'"
    )
    textes = (
        base.transform_calculate(etiquette=texte)
        .mark_text(align="left", dx=4, color="#334155", fontSize=11)
        .encode(text="etiquette:N")
    )
    return (barres + textes).properties(height=alt.Step(26))


def graphique_offre(df: pd.DataFrame, colonnes: dict[str, str]) -> alt.Chart:
    donnees = offre(df, colonnes).dropna(subset=["pct"])
    return barres_horizontales(
        donnees, "offre", "pct", "% des établissements", ".1f"
    ).encode(
        x=alt.X("pct:Q", title="% des établissements", scale=alt.Scale(domain=[0, 100]))
    )


def vue_initiale(points: pd.DataFrame) -> pdk.ViewState:
    """Cadre la carte sur la sélection, et sur la métropole quand elle domine.

    Sans cela, les outre-mer (de la Guyane à la Polynésie) font dézoomer la carte
    jusqu'au planisphère et la métropole n'est plus qu'un point.
    """
    metropole = points[
        points["latitude"].between(41, 51.5) & points["longitude"].between(-5.5, 10)
    ]
    cadre = metropole if len(metropole) >= len(points) / 2 else points
    etendue = max(
        cadre["latitude"].quantile(0.98) - cadre["latitude"].quantile(0.02),
        cadre["longitude"].quantile(0.98) - cadre["longitude"].quantile(0.02),
        0.02,
    )
    zoom = min(max(math.log2(360 / etendue) - 0.8, 2.0), 13.0)
    return pdk.ViewState(
        latitude=float(cadre["latitude"].median()),
        longitude=float(cadre["longitude"].median()),
        zoom=zoom,
    )


# --- Données ------------------------------------------------------------------------


@st.cache_data(show_spinner="Chargement des 68 000 établissements…")
def charger(chemin: Path) -> pd.DataFrame:
    """Lit les données une seule fois (mises en cache entre deux interactions)."""
    if chemin.suffix == ".parquet":
        donnees = pd.read_parquet(chemin)  # colonnes déjà en texte
    else:
        donnees = pd.read_csv(chemin, dtype=str)  # garde les zéros : 01505, 001
    for colonne in ("latitude", "longitude"):
        donnees[colonne] = pd.to_numeric(donnees[colonne], errors="coerce")
    for colonne in ("type_etablissement", "libelle_region", "libelle_departement"):
        donnees[colonne] = donnees[colonne].fillna("Non renseigné")
    donnees["appartenance_education_prioritaire"] = donnees[
        "appartenance_education_prioritaire"
    ].fillna("Hors éducation prioritaire")
    return donnees


def options(serie: pd.Series) -> list[str]:
    return sorted(serie.dropna().unique())


st.set_page_config(
    page_title="Annuaire de l'éducation · Tableau de bord",
    page_icon="🏫",
    layout="wide",
)
st.markdown(
    """
    <style>
      .block-container {padding-top: 2rem; padding-bottom: 2rem;}
      .bandeau {background: linear-gradient(90deg, #1E3A8A 0%, #1D4ED8 100%);
                color: white; padding: 1.4rem 1.8rem; border-radius: 14px;
                margin-bottom: 1.2rem;}
      .bandeau h1 {color: white; font-size: 1.9rem; margin: 0; padding: 0;}
      .bandeau p {color: #DBEAFE; margin: .35rem 0 0 0; font-size: .95rem;}
      [data-testid="stMetric"] {background: #FFFFFF;}
      [data-testid="stMetricValue"] {font-size: 1.9rem; color: #0F172A;}
      .stTabs [data-baseweb="tab-list"] {gap: .4rem;}
      .stTabs [data-baseweb="tab"] {font-weight: 600;}
      .note {color: #64748B; font-size: .82rem;}
    </style>
    """,
    unsafe_allow_html=True,
)

if not FICHIER.exists():
    st.error(
        f"Fichier introuvable : `{FICHIER}`. Lancez d'abord l'ingestion "
        "(`uv run python -m annuaire --sauvegarder`)."
    )
    st.stop()

df = charger(FICHIER)
mise_a_jour = pd.to_datetime(df["date_maj_ligne"], errors="coerce").max()
date_maj = mise_a_jour.strftime("%d/%m/%Y") if pd.notna(mise_a_jour) else "inconnue"

st.markdown(
    f"""
    <div class="bandeau">
      <h1>🏫 Annuaire des établissements scolaires</h1>
      <p>{nombre(len(df))} établissements ouverts en France · source : Annuaire de
      l'éducation, ministère de l'Éducation nationale (data.education.gouv.fr) ·
      données du {date_maj}</p>
    </div>
    """,
    unsafe_allow_html=True,
)

# --- Filtres --------------------------------------------------------------------
with st.sidebar:
    st.header("Filtres")
    recherche = st.text_input("Nom, commune ou UAI", placeholder="ex. Victor Hugo")
    regions = st.multiselect("Région", options(df["libelle_region"]))
    base_dep = df[df["libelle_region"].isin(regions)] if regions else df
    departements = st.multiselect(
        "Département", options(base_dep["libelle_departement"])
    )
    types = st.multiselect("Type d'établissement", options(df["type_etablissement"]))
    statut = st.segmented_control(
        "Statut", ["Public", "Privé"], selection_mode="multi", default=None
    )
    prioritaire = st.multiselect(
        "Éducation prioritaire", ["REP+", "REP", "Hors éducation prioritaire"]
    )
    with st.expander("Services"):
        services_coches = [
            colonne
            for libelle, colonne in {
                "Restauration": "restauration",
                "Internat": "hebergement",
                "ULIS": "ulis",
                "Formations post-bac": "post_bac",
            }.items()
            if st.checkbox(libelle)
        ]
    st.divider()
    st.caption(
        "Un taux est calculé parmi les établissements dont l'information est "
        "renseignée : une case vide n'est ni un oui ni un non."
    )

masque = pd.Series(True, index=df.index)
if recherche:
    texte = recherche.strip()
    masque &= (
        df["nom_etablissement"].str.contains(texte, case=False, na=False, regex=False)
        | df["nom_commune"].str.contains(texte, case=False, na=False, regex=False)
        | df["identifiant_de_l_etablissement"].str.contains(
            texte, case=False, na=False, regex=False
        )
    )
if regions:
    masque &= df["libelle_region"].isin(regions)
if departements:
    masque &= df["libelle_departement"].isin(departements)
if types:
    masque &= df["type_etablissement"].isin(types)
if statut:
    masque &= df["statut_public_prive"].isin(statut)
if prioritaire:
    masque &= df["appartenance_education_prioritaire"].isin(prioritaire)
for colonne in services_coches:
    masque &= drapeau(df[colonne]) == 1

sel = df[masque]

if sel.empty:
    st.warning("Aucun établissement ne correspond à ces filtres.")
    st.stop()

# --- Indicateurs clés -----------------------------------------------------------
t_rep = taux_education_prioritaire(sel)
t_cantine = taux(sel["restauration"])
t_internat = taux(sel["hebergement"])
t_ulis = taux(sel["ulis"])
prive = sel[sel["statut_public_prive"] == "Privé"]
hors_contrat = int((prive["type_contrat_prive"] == "HORS CONTRAT").sum())
filtre_actif = len(sel) < len(df)

k1, k2, k3, k4, k5, k6 = st.columns(6)
k1.metric(
    "Établissements",
    nombre(len(sel)),
    delta=(
        f"{pourcent(len(sel) / len(df) * 100)} du total"
        if filtre_actif
        else f"{sel['code_departement'].nunique()} départements"
    ),
    delta_color="off",
    delta_arrow="off",
    border=True,
    help="Établissements ouverts correspondant aux filtres.",
)
k2.metric(
    "Part du public",
    pourcent(part_public(sel)),
    delta=f"{nombre(len(prive))} privés",
    delta_color="off",
    delta_arrow="off",
    border=True,
    help="Public / (public + privé), parmi les statuts renseignés.",
)
k3.metric(
    "Éduc. prioritaire",
    pourcent(t_rep.pct),
    delta=f"{nombre(t_rep.oui)} en REP / REP+",
    delta_color="off",
    delta_arrow="off",
    border=True,
    help="Part des écoles et collèges classés REP ou REP+.",
)
k4.metric(
    "Restauration",
    pourcent(t_cantine.pct),
    delta=f"{nombre(t_cantine.oui)} cantines",
    delta_color="off",
    delta_arrow="off",
    border=True,
    help=sous_titre(t_cantine, "avec restauration"),
)
k5.metric(
    "Internat",
    pourcent(t_internat.pct),
    delta=f"{nombre(t_internat.oui)} internats",
    delta_color="off",
    delta_arrow="off",
    border=True,
    help=sous_titre(t_internat, "avec internat"),
)
k6.metric(
    "Accueil ULIS",
    pourcent(t_ulis.pct),
    delta=f"{nombre(t_ulis.oui)} dispositifs",
    delta_color="off",
    delta_arrow="off",
    border=True,
    help="Unités localisées pour l'inclusion scolaire (élèves en situation de "
    "handicap). " + sous_titre(t_ulis, "avec ULIS"),
)

st.write("")
vue, carte, territoires, formation, annuaire = st.tabs(
    [
        "📊 Vue d'ensemble",
        "🗺️ Carte",
        "📍 Territoires",
        "🎓 Offre de formation",
        "📋 Annuaire",
    ]
)

# --- Vue d'ensemble -------------------------------------------------------------
with vue:
    gauche, droite = st.columns([3, 2], gap="large")
    with gauche:
        st.subheader("Établissements par type et par statut")
        par_type = repartition_statut(sel, "type_etablissement")
        ordre = (
            par_type.groupby("type_etablissement")["etablissements"]
            .sum()
            .sort_values(ascending=False)
            .index.tolist()
        )
        st.altair_chart(
            alt.Chart(par_type)
            .mark_bar(cornerRadiusEnd=3)
            .encode(
                y=alt.Y(
                    "type_etablissement:N",
                    sort=ordre,
                    title=None,
                    axis=alt.Axis(labelLimit=230),
                ),
                x=alt.X(
                    "etablissements:Q",
                    title="Établissements",
                    stack=True,
                    axis=AXE_ENTIERS,
                ),
                color=alt.Color(
                    "statut:N",
                    scale=ECHELLE_STATUT,
                    legend=alt.Legend(title=None, orient="top"),
                ),
                order=alt.Order("statut:N", sort="descending"),
                tooltip=[
                    alt.Tooltip("type_etablissement:N", title="Type"),
                    alt.Tooltip("statut:N", title="Statut"),
                    alt.Tooltip("etablissements:Q", title="Établissements", format=","),
                ],
            )
            .properties(height=alt.Step(30)),
            width="stretch",
        )
    with droite:
        st.subheader("Public et privé")
        statuts = repartition_statut(sel.assign(tout="tout"), "tout")
        total = statuts["etablissements"].sum()
        statuts["part"] = statuts["etablissements"] / total * 100
        anneau = (
            alt.Chart(statuts)
            .mark_arc(innerRadius=70, outerRadius=115, cornerRadius=3)
            .encode(
                theta=alt.Theta("etablissements:Q"),
                color=alt.Color(
                    "statut:N",
                    scale=ECHELLE_STATUT,
                    legend=alt.Legend(title=None, orient="bottom"),
                ),
                tooltip=[
                    alt.Tooltip("statut:N", title="Statut"),
                    alt.Tooltip("etablissements:Q", title="Établissements", format=","),
                    alt.Tooltip("part:Q", title="Part (%)", format=".1f"),
                ],
            )
        )
        centre = (
            alt.Chart(pd.DataFrame({"t": [pourcent(part_public(sel), 0)]}))
            .mark_text(fontSize=30, fontWeight="bold", color=BLEU)
            .encode(text="t:N")
        )
        st.altair_chart((anneau + centre).properties(height=300), width="stretch")
        st.markdown(
            '<p class="note">Au centre : part du public parmi les statuts connus.</p>',
            unsafe_allow_html=True,
        )

    gauche, droite = st.columns([3, 2], gap="large")
    with gauche:
        st.subheader("Ouvertures d'établissements depuis 2000")
        ouvertures = ouvertures_par_annee(sel, depuis=2000)
        st.altair_chart(
            alt.Chart(ouvertures)
            .mark_area(
                line={"color": BLEU},
                color=alt.Gradient(
                    gradient="linear",
                    stops=[
                        alt.GradientStop(color="#FFFFFF", offset=0),
                        alt.GradientStop(color="#93C5FD", offset=1),
                    ],
                    x1=1,
                    x2=1,
                    y1=1,
                    y2=0,
                ),
            )
            .encode(
                x=alt.X(
                    "annee:O",
                    title=None,
                    axis=alt.Axis(
                        labelAngle=0,
                        labelExpr="datum.value % 5 == 0 ? datum.value : ''",
                    ),
                ),
                y=alt.Y("ouvertures:Q", title="Ouvertures"),
                tooltip=[
                    alt.Tooltip("annee:O", title="Année"),
                    alt.Tooltip("ouvertures:Q", title="Ouvertures"),
                ],
            )
            .properties(height=260),
            width="stretch",
        )
        st.markdown(
            '<p class="note">Établissements encore ouverts aujourd\'hui, selon leur '
            "date d'ouverture. L'année en cours est incomplète.</p>",
            unsafe_allow_html=True,
        )
    with droite:
        st.subheader("Le privé, par type de contrat")
        contrats = (
            prive["type_contrat_prive"]
            .map(CONTRATS_PRIVE)
            .fillna("Autre ou inconnu")
            .value_counts()
            .rename_axis("contrat")
            .reset_index(name="etablissements")
        )
        if contrats.empty:
            st.info("Aucun établissement privé dans la sélection.")
        else:
            st.altair_chart(
                barres_horizontales(
                    contrats,
                    "contrat",
                    "etablissements",
                    "Établissements",
                    couleur=COULEURS_STATUT["Privé"],
                ),
                width="stretch",
            )
            st.markdown(
                f'<p class="note">{nombre(hors_contrat)} établissements privés hors '
                "contrat : l'État n'y rémunère pas les enseignants.</p>",
                unsafe_allow_html=True,
            )

# --- Carte ----------------------------------------------------------------------
with carte:
    points = sel.dropna(subset=["latitude", "longitude"]).copy()
    max_points = 25_000
    if len(points) > max_points:
        st.caption(
            f"{nombre(len(points))} établissements : affichage d'un échantillon de "
            f"{nombre(max_points)}. Filtrez pour tout voir."
        )
        points = points.sample(max_points, random_state=0)
    points["couleur"] = [
        RGB_STATUT.get(statut_, RGB_STATUT["Non renseigné"])
        for statut_ in points["statut_public_prive"]
    ]
    points["statut"] = points["statut_public_prive"].fillna("Non renseigné")
    st.markdown(
        " &nbsp; ".join(
            f'<span style="color:{c}">●</span> {s}' for s, c in COULEURS_STATUT.items()
        ),
        unsafe_allow_html=True,
    )
    st.pydeck_chart(
        pdk.Deck(
            layers=[
                pdk.Layer(
                    "ScatterplotLayer",
                    data=points[
                        [
                            "longitude",
                            "latitude",
                            "couleur",
                            "nom_etablissement",
                            "nom_commune",
                            "statut",
                        ]
                    ],
                    get_position="[longitude, latitude]",
                    get_fill_color="couleur",
                    get_radius=120,
                    radius_min_pixels=2,
                    radius_max_pixels=8,
                    opacity=0.8,
                    pickable=True,
                )
            ],
            initial_view_state=vue_initiale(points),
            tooltip={
                "html": "<b>{nom_etablissement}</b><br/>{nom_commune} · {statut}",
                "style": {"fontSize": "12px"},
            },
        ),
        height=620,
    )

# --- Territoires ----------------------------------------------------------------
with territoires:
    gauche, droite = st.columns(2, gap="large")
    with gauche:
        st.subheader("Part du public par région")
        par_region = part_public_par(sel, "libelle_region").dropna(
            subset=["part_public_pct"]
        )
        nationale = part_public(sel)
        barres = barres_horizontales(
            par_region, "libelle_region", "part_public_pct", "Part du public (%)", ".1f"
        )
        repere = (
            alt.Chart(pd.DataFrame({"x": [nationale]}))
            .mark_rule(color="#DC2626", strokeDash=[5, 4], size=2)
            .encode(x="x:Q")
        )
        st.altair_chart(barres + repere, width="stretch")
        st.markdown(
            f'<p class="note">En pointillés rouges : la moyenne de la sélection '
            f"({pourcent(nationale)}).</p>",
            unsafe_allow_html=True,
        )
    with droite:
        st.subheader("Les 15 départements les mieux dotés")
        top = sel["libelle_departement"].value_counts().head(15).index.tolist()
        par_dep = repartition_statut(
            sel[sel["libelle_departement"].isin(top)], "libelle_departement"
        )
        st.altair_chart(
            alt.Chart(par_dep)
            .mark_bar(cornerRadiusEnd=3)
            .encode(
                y=alt.Y(
                    "libelle_departement:N",
                    sort=top,
                    title=None,
                    axis=alt.Axis(labelLimit=230),
                ),
                x=alt.X("etablissements:Q", title="Établissements", axis=AXE_ENTIERS),
                color=alt.Color(
                    "statut:N",
                    scale=ECHELLE_STATUT,
                    legend=alt.Legend(title=None, orient="top"),
                ),
                order=alt.Order("statut:N", sort="descending"),
                tooltip=[
                    alt.Tooltip("libelle_departement:N", title="Département"),
                    alt.Tooltip("statut:N", title="Statut"),
                    alt.Tooltip("etablissements:Q", title="Établissements", format=","),
                ],
            )
            .properties(height=alt.Step(26)),
            width="stretch",
        )

    st.subheader("Tableau comparatif des départements")
    lignes = []
    for (code, libelle), groupe in sel.groupby(
        ["code_departement", "libelle_departement"], observed=True
    ):
        lignes.append(
            {
                "Code": code,
                "Département": libelle,
                "Établissements": len(groupe),
                "Part du public": part_public(groupe),
                "Éduc. prioritaire": taux_education_prioritaire(groupe).pct,
                "Restauration": taux(groupe["restauration"]).pct,
                "Internat": taux(groupe["hebergement"]).pct,
            }
        )
    comparatif = pd.DataFrame(lignes).sort_values("Établissements", ascending=False)
    pourcentage = {"min_value": 0, "max_value": 100, "format": "%.1f %%"}
    st.dataframe(
        comparatif,
        hide_index=True,
        height=420,
        column_config={
            "Établissements": st.column_config.NumberColumn(format="localized"),
            "Part du public": st.column_config.ProgressColumn(**pourcentage),
            "Éduc. prioritaire": st.column_config.ProgressColumn(
                help="Part des écoles et collèges en REP ou REP+", **pourcentage
            ),
            "Restauration": st.column_config.ProgressColumn(**pourcentage),
            "Internat": st.column_config.ProgressColumn(**pourcentage),
        },
    )

# --- Offre de formation ---------------------------------------------------------
with formation:
    st.markdown(
        '<p class="note">Chaque barre : part des établissements qui proposent '
        "l'offre, parmi ceux pour lesquels l'information est renseignée (survolez "
        "une barre pour voir les effectifs).</p>",
        unsafe_allow_html=True,
    )
    c1, c2, c3 = st.columns(3, gap="large")
    with c1:
        st.subheader("Services et dispositifs")
        st.altair_chart(graphique_offre(sel, SERVICES), width="stretch")
    with c2:
        st.subheader("Offre des lycées")
        lycees = sel[sel["type_etablissement"] == "Lycée"]
        if lycees.empty:
            st.info("Aucun lycée dans la sélection.")
        else:
            st.altair_chart(graphique_offre(lycees, LYCEES), width="stretch")
            st.caption(f"Sur {nombre(len(lycees))} lycées.")
    with c3:
        st.subheader("Sections spécifiques")
        secondaire = sel[sel["type_etablissement"].isin(["Collège", "Lycée"])]
        if secondaire.empty:
            st.info("Aucun collège ni lycée dans la sélection.")
        else:
            st.altair_chart(graphique_offre(secondaire, SECTIONS), width="stretch")
            st.caption(f"Sur {nombre(len(secondaire))} collèges et lycées.")

# --- Annuaire -------------------------------------------------------------------
with annuaire:
    tableau = sel[list(COLONNES_AFFICHEES)].rename(columns=COLONNES_AFFICHEES)
    st.dataframe(
        tableau,
        hide_index=True,
        height=560,
        column_config={"Site web": st.column_config.LinkColumn("Site web")},
    )
    st.download_button(
        "⬇️ Télécharger la sélection (CSV)",
        sel.to_csv(index=False).encode("utf-8"),
        file_name="etablissements_selection.csv",
        mime="text/csv",
        type="primary",
    )

st.divider()
st.caption(
    "Projet annuaire · pipeline Python (API → Parquet partitionné → PostgreSQL) · "
    "code source : github.com/IMANEMS/annuaire"
)
