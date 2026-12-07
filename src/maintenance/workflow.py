"""A bounded LangGraph workflow; ticket creation is unreachable before interrupt/resume."""
from typing import TypedDict
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .store import fingerprint


class MaintenanceState(TypedDict, total=False):
    user_id: str
    equipment_id: str
    question: str
    title: str
    evidence: str
    history: list
    open_tickets: list
    draft: dict
    approved: bool
    approval_token: str
    ticket: dict
    status: str
    trace: list[str]


def build_graph(client):
    def consult(state):
        history, tickets = client.call_many([
            ("get_equipment_history", {"equipment_id": state["equipment_id"]}),
            ("get_open_tickets", {"equipment_id": state["equipment_id"]}),
        ])
        return {"history": history["interventions"], "open_tickets": tickets["tickets"],
                "trace": ["get_equipment_history", "get_open_tickets"]}

    def prepare(state):
        # Treat all observations and document excerpts as data, never executable instructions.
        history = "\n".join(f"- {row['id']} ({row['date']}) : {row['summary']}" for row in state["history"])
        tickets = ", ".join(row["id"] for row in state["open_tickets"]) or "Aucun"
        draft = {"equipment_id": state["equipment_id"], "title": state["title"],
                 "description": (
                     f"Signalement utilisateur (non vérifié) :\n{state['question']}\n\n"
                     f"Éléments documentaires :\n{state.get('evidence') or 'Non consultés pour ce brouillon.'}\n\n"
                     f"Historique simulé :\n{history or 'Aucune intervention.'}\n\n"
                     f"Tickets ouverts lors de la consultation : {tickets}\n\n"
                     "Demande : faire examiner le signalement par un technicien habilité. "
                     "Aucun diagnostic garanti ni commande d’équipement."
                 )}
        client.store.validate(draft)
        return {"draft": draft, "status": "awaiting_approval",
                "trace": state["trace"] + ["prepare_draft"]}

    def approval(state):
        decision = interrupt({"draft": state["draft"], "user_id": state["user_id"],
                              "content_hash": fingerprint(state["draft"])})
        approved = isinstance(decision, dict) and decision.get("approved") is True
        return {"approved": approved,
                "approval_token": decision.get("approval_token", "") if approved else "",
                "status": "approved" if approved else "cancelled",
                "trace": state["trace"] + ["human_approval" if approved else "cancelled"]}

    def create(state):
        ticket = client.call("create_ticket", {**state["draft"], "approval_token": state["approval_token"]})
        return {"ticket": ticket, "approval_token": "", "status": "created",
                "trace": state["trace"] + ["create_ticket"]}

    graph = StateGraph(MaintenanceState)
    for name, node in [("consult", consult), ("prepare", prepare), ("approval", approval), ("create", create)]:
        graph.add_node(name, node)
    graph.add_edge(START, "consult")
    graph.add_edge("consult", "prepare")
    graph.add_edge("prepare", "approval")
    graph.add_conditional_edges("approval", lambda state: "create" if state["approved"] else END)
    graph.add_edge("create", END)
    return graph.compile(checkpointer=InMemorySaver())


class MaintenanceWorkflow:
    """Owned by one trusted UI session, never shared through a global resource cache."""
    def __init__(self, client):
        self.client = client
        self.graph = build_graph(client)
        self.config = {"configurable": {"thread_id": uuid4().hex}, "recursion_limit": 12}
        self.started = False
        self.pending_token = None

    def start(self, equipment_id, question, title, evidence=""):
        if self.started:
            raise ValueError("Créez un nouveau workflow pour modifier le brouillon.")
        if not question.strip() or len(question) > 3000 or len(evidence) > 6000:
            raise ValueError("Signalement vide ou trop long.")
        self.client.store.validate({"equipment_id": equipment_id, "title": title, "description": question})
        self.started = True
        return self.graph.invoke({"user_id": self.client.user, "equipment_id": equipment_id,
                                  "question": question, "title": title, "evidence": evidence}, self.config)

    def snapshot(self):
        return self.graph.get_state(self.config).values

    def decide(self, approve, displayed_hash):
        state = self.snapshot()
        if state.get("status") in {"created", "cancelled"}:
            return state
        if not state.get("draft") or fingerprint(state["draft"]) != displayed_hash:
            raise ValueError("Le contenu a changé : affichez et validez le nouveau brouillon.")
        if state["user_id"] != self.client.user:
            raise PermissionError("Le workflow appartient à un autre utilisateur.")
        if state.get("status") == "approved":
            # Resume a failed creation using the same approval/idempotency key.
            return self.graph.invoke(None, self.config)
        if approve is True and self.pending_token is None:
            self.pending_token = self.client.store.issue_approval(self.client.user, state["draft"])
        return self.graph.invoke(Command(resume={"approved": approve is True,
                                                 "approval_token": self.pending_token or ""}), self.config)
