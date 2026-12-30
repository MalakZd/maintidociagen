"""Stage 3 screen in the existing Streamlit application."""
import os

import streamlit as st

from src.maintenance.client import MaintenanceClient
from src.maintenance.store import MaintenanceStore, fingerprint
from src.maintenance.workflow import MaintenanceWorkflow


def render():
    st.title("Interventions et tickets")
    st.caption("Étape 3 · LangGraph + MCP · Service de maintenance simulé")
    st.info("Les interventions sont fictives. Les tickets sont enregistrés uniquement dans la base locale de démonstration.")
    store = MaintenanceStore()
    store.bootstrap()
    user = os.environ.get("MAINTIDOC_DEMO_USER", "technicien-demo")
    client = MaintenanceClient(store, user)
    st.caption(f"Identité locale configurée : {user} · Équipement : PACIFIC-01")

    with st.expander("Consulter l’historique et les tickets ouverts", expanded=True):
        if st.button("Actualiser les données de maintenance"):
            try:
                with st.spinner("Consultation du serveur MCP…"):
                    history, tickets = client.call_many([
                        ("get_equipment_history", {"equipment_id": "PACIFIC-01"}),
                        ("get_open_tickets", {"equipment_id": "PACIFIC-01"}),
                    ])
                st.session_state["maintenance_data"] = (history, tickets)
            except Exception:
                st.error("Consultation impossible : vérifiez les droits du compte et le service MCP local.")
        if "maintenance_data" in st.session_state:
            history, tickets = st.session_state["maintenance_data"]
            st.markdown("**Historique simulé**")
            st.dataframe(history["interventions"], hide_index=True, use_container_width=True)
            st.markdown("**Tickets ouverts**")
            if tickets["tickets"]:
                st.dataframe(tickets["tickets"], hide_index=True, use_container_width=True)
            else:
                st.caption("Aucun ticket ouvert.")

    with st.form("maintenance_draft"):
        title = st.text_input("Titre du ticket", value="Contrôle du panneau de commande", max_chars=160)
        question = st.text_area("Signalement à examiner", max_chars=3000,
                                placeholder="Un voyant orange est visible sur le panneau. Consulter l’historique et préparer une demande de contrôle.")
        existing_result = st.session_state.get("result")
        attach = st.checkbox("Joindre la dernière réponse documentaire et ses références", disabled=not bool(existing_result))
        if existing_result:
            st.caption(f"Réponse disponible pour : {existing_result[0]}")
        st.caption("La préparation consulte l’historique et les tickets via MCP. Elle ne crée aucun ticket.")
        prepare = st.form_submit_button("Préparer le brouillon", type="primary")
    if prepare:
        try:
            evidence = ""
            if attach and existing_result:
                q, answer, _, sources, _ = existing_result
                pages = ", ".join(f"p.{page} ({kind})" for page, kind, _ in sources)
                evidence = f"Question : {q}\n{answer}\nPages consultées : {pages or 'Aucune'}"
            workflow = MaintenanceWorkflow(client)
            with st.spinner("Historique → tickets ouverts → préparation du brouillon…"):
                workflow.start("PACIFIC-01", question, title, evidence)
            st.session_state["maintenance_workflow"] = workflow
        except ValueError as exc:
            st.error(str(exc))
        except Exception:
            st.error("Préparation impossible. Aucun ticket n’a été créé. Vérifiez le service MCP et vos droits.")

    workflow = st.session_state.get("maintenance_workflow")
    if not workflow:
        return
    state = workflow.snapshot()
    if state.get("draft"):
        draft = state["draft"]
        st.subheader("Brouillon du ticket")
        st.caption(f"Équipement : {draft['equipment_id']} · Auteur de la validation : {workflow.client.user}")
        st.text(draft["title"])
        st.text(draft["description"])
        if state.get("open_tickets"):
            st.warning("Des tickets sont déjà ouverts pour cet équipement. Vérifiez leur contenu avant d’approuver une nouvelle demande.")
    status = state.get("status")
    if status in {"awaiting_approval", "approved"}:
        if status == "awaiting_approval":
            st.warning("Le brouillon attend votre validation avant la création du ticket.")
        else:
            st.warning("Votre approbation est enregistrée. Réessayez pour obtenir la confirmation du serveur.")
        with st.form("approve_" + workflow.config["configurable"]["thread_id"]):
            confirmed = st.checkbox("J’ai relu le contenu exact ci-dessus et j’autorise la création de ce ticket simulé.")
            approve = st.form_submit_button("Approuver et créer le ticket" if status == "awaiting_approval" else "Réessayer la création approuvée", type="primary")
            cancel = st.form_submit_button("Refuser le brouillon", disabled=status == "approved")
        if approve or cancel:
            if approve and not confirmed:
                st.error("Cochez la confirmation après avoir relu le brouillon.")
            else:
                try:
                    with st.spinner("Validation et traitement par le serveur MCP…"):
                        workflow.decide(approve, fingerprint(state["draft"]))
                    if approve:
                        st.session_state.pop("maintenance_data", None)
                    st.rerun()
                except Exception:
                    if status == "awaiting_approval" and workflow.snapshot().get("status") == "approved":
                        st.rerun()
                    st.error("Action non confirmée. Vérifiez les droits du compte et la disponibilité du service MCP, puis réessayez.")
    elif status == "created":
        st.success(f"Ticket simulé créé : {state['ticket']['id']}")
        st.json(state["ticket"])
    elif status == "cancelled":
        st.info("Brouillon refusé. Aucun ticket créé par ce workflow.")
    with st.expander("Trace du workflow", expanded=True):
        st.write(" → ".join(state.get("trace", [])))
        st.caption(f"État : {status}")
