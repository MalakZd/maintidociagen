import os, sys
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["PYTHONUTF8"] = "1"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))

import streamlit as st

import subprocess, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.access import document_access, register_upload
from src.config import DB

DEMO_USER = os.environ.get("MAINTIDOC_DEMO_USER", "technicien-demo")

st.set_page_config(page_title="MAINTiDOC · Assistant maintenance", page_icon="🔧", layout="wide")
st.html("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@400;600;700;800&display=swap');
:root { color-scheme: light; }
.stApp { background: #f5f7fa; color: #172c40; font-family: 'DM Sans', sans-serif; }
h1,h2,h3 { font-family: 'Manrope', sans-serif !important; color: #172c40; }
[data-testid="stHeader"] { background: transparent; }
[data-testid="stMainBlockContainer"] { max-width: 1190px; padding-top: 2.5rem; padding-bottom: 2rem; }
[data-testid="stSidebar"] { background: #fff; border-right: 1px solid #e3e9ee; }
[data-testid="stSidebar"] h2 { font-size: 1rem; }
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] { gap: .85rem; }
.brand { font: 800 25px 'Manrope', sans-serif; letter-spacing: -1px; margin-bottom: 4px; }
.brand span { color: #008579; }
.eyebrow { color: #008579; font-size: 11px; font-weight: 700; letter-spacing: 2px; text-transform: uppercase; }
.muted { color: #617285; font-size: 13px; line-height: 1.7; }
.document-card { padding: 18px; background: #f2f7f7; border: 1px solid #dce9e7; border-radius: 14px; }
.document-icon { font-size: 24px; margin-bottom: 10px; }
.document-title { font-weight: 700; font-size: 14px; margin-bottom: 6px; }
.tag { display: inline-block; color: #23766b; background: #e0f1ec; padding: 4px 9px; border-radius: 6px; font-size: 11px; font-weight: 600; margin-top: 12px; }
.hero { padding: 32px 36px; border-radius: 20px; background: #123b43; position: relative; overflow: hidden; margin: 10px 0 20px; }
.hero:after { content: ''; width: 240px; height: 240px; border: 40px solid #ffffff08; border-radius: 50%; position: absolute; right: -55px; top: -100px; pointer-events: none; }
.hero .eyebrow { color: #80d8c5; }
.hero h1 { color: white; font-size: clamp(25px, 3vw, 37px); font-weight: 800; letter-spacing: -1.2px; line-height: 1.25; margin: 12px 0; padding: 0; }
.hero p { color: #c1d8db; max-width: 610px; font-size: 15px; margin: 0; line-height: 1.7; }
.section-label { font-weight: 700; font-size: 15px; margin: 10px 0 6px; }
[data-testid="stForm"] { background: white; border: 1px solid #e0e7ed; border-radius: 16px; padding: 22px; }
[data-testid="stForm"] label, [data-testid="stForm"] label p,
[data-testid="stForm"] [data-testid="stCaptionContainer"] { color: #000 !important; }
.stTextInput [data-baseweb="input"],
.stTextInput [data-baseweb="base-input"] { background-color: #fff !important; border-radius: 10px; }
.stTextInput input { background-color: #fff !important; color: #000 !important; -webkit-text-fill-color: #000 !important; caret-color: #000; }
.stTextInput input::placeholder { color: #595959 !important; -webkit-text-fill-color: #595959 !important; opacity: 1; }
.stTextArea textarea { background: #fff !important; color: #000 !important; -webkit-text-fill-color: #000 !important; caret-color: #000; }
.stTextArea textarea::placeholder { color: #595959 !important; -webkit-text-fill-color: #595959 !important; }
[data-testid="stSidebar"] label p, .brand, .document-title { color: #172c40 !important; }
.stButton button, .stFormSubmitButton button { border-radius: 10px; min-height: 44px; font-weight: 600; }
.stButton button[kind="secondary"] { background: white; border: 1px solid #dde5eb; color: #244354; }
.stButton button[kind="secondary"]:hover { border-color: #008579; background: #edf7f4; color: #00776a; }
button[kind="primary"] { background: #008579; border-color: #008579; color: white; }
button[kind="primary"]:hover { background: #006d64; border-color: #006d64; }
.empty { text-align: center; padding: 36px 18px; margin-top: 16px; border: 1px dashed #cddae2; border-radius: 16px; }
.empty-icon { margin: auto auto 12px; color: #008579; font-size: 28px; }
.empty strong { display: block; font-size: 16px; margin-bottom: 6px; }
.footer { margin-top: 28px; padding-top: 16px; border-top: 1px solid #dfe6ec; color: #66788a; font-size: 12px; }
[data-testid="stExpander"] { background: white; border-radius: 12px; }
@media(max-width: 640px) { .hero { padding: 24px; } [data-testid="stMainBlockContainer"] { padding-top: 1rem; } }
</style>
""")

def purge_source(stem: str):
    """Supprime les anciens chunks de ce document pour éviter les doublons."""
    import psycopg2
    try:
        c = psycopg2.connect(**DB)
        with c, c.cursor() as cur:
            cur.execute("DELETE FROM data_maintidoc_text WHERE metadata_->>'source' = %s", (stem,))
        c.close()
    except Exception as e:
        st.warning(f"Purge impossible (premier import ?) : {e}")

with st.sidebar:
    st.html('<div class="brand">MAINT<span>i</span>DOC<span>.</span></div><div class="muted">Votre documentation, à portée de main.</div>')
    section = st.radio("Espace de travail", ["Assistant documentaire", "Interventions et tickets"])
    st.divider()
    st.html('<div class="eyebrow">Bibliothèque</div>')
    st.html('''<div class="document-card"><div class="document-icon">▤</div>
        <div class="document-title">Compresseur Pacific</div><div class="muted">Nardi · Manuel d’utilisation<br>59 pages de documentation</div>
        <span class="tag">Document de référence</span></div>''')
    st.header("Enrichir la bibliothèque")
    st.caption("Ajoutez un manuel pour retrouver ses procédures et ses schémas.")
    up = st.file_uploader("Importer un document PDF", type="pdf")
    if up and st.button("Lancer l'indexation"):
        pdf_path = ROOT / "data" / "pdfs" / up.name
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        pdf_path.write_bytes(up.getbuffer())
        purge_source(pdf_path.stem)
        register_upload(pdf_path.stem, DEMO_USER)
        log = ROOT / "data" / f"ingest_{pdf_path.stem}.log"
        env = {**os.environ, "PYTHONUTF8": "1", "HF_HUB_OFFLINE": "1"}
        proc = subprocess.Popen(
            [sys.executable, "src/ingestion/run_pipeline.py", f"data/pdfs/{up.name}"],
            cwd=ROOT, env=env, stdout=open(log, "w", encoding="utf-8"),
            stderr=subprocess.STDOUT)
        st.session_state["ingest"] = {"pid": proc.pid, "log": str(log),
                                      "name": up.name, "t0": time.time(), "proc": proc}

    ing = st.session_state.get("ingest")
    if ing:
        done = ing["proc"].poll() is not None
        mins = int((time.time() - ing["t0"]) / 60)
        if done and ing["proc"].returncode == 0:
            st.success(f"{ing['name']} indexé ({mins} min).")
        elif done:
            st.error("Échec de l'indexation, voir le journal ci-dessous.")
        else:
            st.info(f"Indexation de {ing['name']} en cours ({mins} min)...")
        if st.button("Actualiser l'état"):
            st.rerun()
        with st.expander("Journal"):
            st.code(Path(ing["log"]).read_text(encoding="utf-8", errors="ignore")[-1500:])

if section == "Interventions et tickets":
    from src.app.maintenance_ui import render
    render()
    st.stop()

@st.cache_resource(show_spinner="Chargement des modèles (1re fois : quelques minutes)...", max_entries=1)
def _load_agent(revision: int):
    """Recharge le module quand la version du fichier change."""
    import importlib
    module = sys.modules.get("agent")
    if module is not None:
        return importlib.reload(module)
    return importlib.import_module("agent")


def load_agent():
    return _load_agent((ROOT / "src" / "agent" / "agent.py").stat().st_mtime_ns)


st.html('<div class="eyebrow">Espace maintenance / Assistant documentaire</div>')
st.html('''<div class="hero"><div class="eyebrow">Comprendre · Diagnostiquer · Entretenir</div>
    <h1>La bonne information.<br>Au bon moment.</h1>
    <p>Interrogez vos manuels en langage naturel. Retrouvez les procédures,
    les solutions de dépannage et les schémas utiles à vos interventions.</p></div>''')

st.html('<div class="section-label">Par où commencer ?</div>')
examples = [
    ("◷  Entretien", "Comment vidanger l'huile du compresseur ?"),
    ("⚙  Dépannage", "Le compresseur ne démarre pas, quelles sont les causes et les remèdes ?"),
    ("↻  Filtres", "Quand remplacer les cartouches de filtre ?"),
    ("⚑  Alarmes", "Que faire en cas d'alarme ?"),
    ("▧  Schémas", "Montre-moi le panneau de commande électronique."),
]
for col, (label, example) in zip(st.columns(5), examples):
    if col.button(label, help=example, use_container_width=True):
        st.session_state["q"] = example

with st.form("question_form"):
    question = st.text_input("Quelle information recherchez-vous ?", key="q",
                             placeholder="Ex. : Comment vidanger l’huile du compresseur ?")
    photo = st.file_uploader("Joindre une photo (facultatif)", type=["jpg", "jpeg", "png"],
                             key="equipment_photo", max_upload_size=10)
    submitted = st.form_submit_button("Rechercher dans les documents →", type="primary")
    st.caption("Une question précise aide à retrouver les passages les plus utiles.")

if submitted:
    if not question.strip():
        st.warning("Saisissez une question pour lancer la recherche.")
    elif photo is not None:
        from httpx import TimeoutException

        from src.agent.photo import InvalidPhoto, answer_photo

        try:
            with st.spinner("Analyse de la photo et consultation des documents…"), document_access(DEMO_USER):
                reply, steps, images = answer_photo(question.strip(), photo.getvalue(), load_agent)
            st.session_state["photo_result"] = (question, photo.name, reply, steps, images)
            if reply.answer:
                sources = [(c.page, c.kind, None) for c in reply.citations]
                st.session_state["result"] = (question, reply.answer, steps, sources, images)
        except InvalidPhoto as exc:
            st.warning(str(exc))
        except TimeoutException:
            st.error("Le délai d’analyse est dépassé. Vous pouvez réessayer ou chercher avec une description de l’équipement.")
        except Exception:
            st.error("L’analyse de la photo n’a pas pu aboutir. Vérifiez les services locaux Ollama et PostgreSQL, puis réessayez.")
    else:
        try:
            ag = load_agent()
            images = []
            with st.spinner("Consultation des documents et préparation de votre réponse…"), document_access(DEMO_USER):
                text, steps, sources = ag.run_agent(question, verbose=False, image_results=images)
            st.session_state["result"] = (question, text, steps, sources, images)
            st.session_state.pop("photo_result", None)
        except Exception:
            st.error("La recherche n’a pas pu aboutir. Vérifiez que PostgreSQL et Ollama sont démarrés, puis réessayez.")

photo_result = st.session_state.get("photo_result")
result = st.session_state.get("result")
if photo_result:
    answered_question, filename, reply, steps, images = photo_result
    text = reply.answer
    sources = [(c.source, c.page, c.kind) for c in reply.citations]
elif result:
    answered_question, text, steps, search_sources, images = result
    sources = list(dict.fromkeys((None, page, kind) for page, kind, _ in search_sources))

if photo_result or result:
    st.divider()
    st.caption(f"Résultats pour : {answered_question}")
    if photo_result:
        with st.expander("Observations sur la photo", expanded=True):
            st.text(filename)
            if reply.observation.description:
                st.text(reply.observation.description)
            for uncertainty in reply.observation.uncertainties:
                st.text(uncertainty)
        if reply.clarification:
            st.info(reply.clarification)
        ranking = next((args for name, args in steps if name == "classement_multimodal"), None)
        if ranking and ranking["results"]:
            with st.expander("Classement documentaire"):
                if ranking["model"]:
                    st.caption(f"Reranker · {ranking['model']}")
                else:
                    st.caption("Fusion seule · reranker local indisponible")
                if not ranking["clip_available"]:
                    st.caption("Recherche CLIP indisponible")
                st.dataframe(ranking["results"], hide_index=True)

    if text or not photo_result:
        col1, col2 = st.columns([3, 1], gap="large")
        with col1:
            st.subheader("Votre réponse")
            st.markdown(text)
        with col2:
            st.subheader("Sources consultées")
            labels = {"text": "Texte", "table": "Tableau", "image": "Image"}
            for source, page, typ in sources:
                page_label = f"**Page {page}** · {labels.get(typ, typ)}"
                st.markdown(f"{source} · {page_label}" if source else page_label)
            if not sources:
                st.caption("Aucune page citée pour cette réponse.")
            if not photo_result:
                with st.expander("Détails de la recherche"):
                    for name, args in steps:
                        st.caption(labels.get(name.removeprefix("search_").rstrip("s"), name))
                        st.write(args.get("query", args))

    if images:
        st.subheader("Images retrouvées")
        for source, page, image_path, score in images:
            path = Path(image_path)
            if not path.is_absolute():
                path = ROOT / path
            caption = f"{source} · p.{page}"
            if score is not None:
                caption += f" · similarité CLIP {score:.2f}"
            if not path.is_file():
                st.warning(f"Image indisponible : {source}, page {page}.")
                continue
            try:
                st.image(str(path), caption=caption, width=600)
            except (OSError, ValueError):
                st.warning(f"Impossible d’afficher l’image : {source}, page {page}.")
    elif (text or not photo_result) and any(name == "search_images" for name, _ in steps):
        st.info("Aucune image à afficher pour cette recherche.")
else:
    st.html('''<div class="empty"><div class="empty-icon">⌕</div>
        <strong>Votre prochaine réponse commence ici</strong>
        <div class="muted">Choisissez un sujet ou posez votre question.<br>
        La réponse et les pages consultées apparaîtront dans cet espace.</div></div>''')

st.html('<div class="footer">MAINTiDOC · Aide documentaire à la maintenance. Ne pilote aucun équipement et ne remplace pas un technicien habilité.</div>')
