"""Local stdio MCP server; authentication is supplied by the trusted host process."""
import os

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from .store import DEFAULT_HOME, MaintenanceStore

server = MCPServer("MAINTiDOC maintenance (simulation)")
store = MaintenanceStore(os.environ.get("MAINTIDOC_MAINTENANCE_HOME", str(DEFAULT_HOME)))


def identity():
    # Never accept user_id as a model-controlled tool argument.
    return store.authenticate(os.environ.get("MAINTIDOC_MCP_CREDENTIAL", ""))


def checked(action):
    try:
        return action()
    except (PermissionError, ValueError) as exc:
        raise ToolError(str(exc)) from None


@server.tool()
def get_equipment_history(equipment_id: str) -> dict:
    """Consulte l'historique fictif d'un équipement autorisé."""
    return checked(lambda: {"simulation": True, "interventions": store.get_history(identity(), equipment_id)})


@server.tool()
def get_open_tickets(equipment_id: str) -> dict:
    """Consulte les tickets ouverts du service de démonstration."""
    return checked(lambda: {"simulation": True, "tickets": store.get_tickets(identity(), equipment_id)})


@server.tool()
def create_ticket(equipment_id: str, title: str, description: str, approval_token: str) -> dict:
    """Crée un ticket simulé uniquement avec une approbation humaine valide et liée au contenu."""
    return checked(lambda: store.create_ticket(identity(), {
        "equipment_id": equipment_id, "title": title, "description": description,
    }, approval_token))


if __name__ == "__main__":
    server.run(transport="stdio")
