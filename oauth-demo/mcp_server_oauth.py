"""MCP-Server mit OAuth-Prüfung pro Tool-Aufruf (Keycloak als Identity Provider).

Zweck: Bei JEDEM Aufruf wird das Bearer-Token des Nutzers geprüft (Signatur,
Ablauf, Issuer, Audience). Welche Tools die KI nutzen darf, hängt an den
Realm-Rollen des angemeldeten Nutzers (`sap_read`, `sap_write`), nicht an
einem technischen Sammel-User.

Ehrlicher Hinweis: Die SAP-Sandbox kennt keine Benutzer, sie wird nur per
API-Key angesprochen. In einem echten System würde das Nutzer-Token
weitergereicht (z. B. BTP Destination mit Principal Propagation oder OAuth2
Token Exchange), damit SAP selbst die Berechtigung prüft. Hier prüft der
MCP-Server die Rolle.
"""

import os
from pathlib import Path

import jwt
import requests
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP


def _load_env_file() -> None:
    """Liest oauth-demo/.env (KEY=VALUE) in os.environ, ohne bestehende Werte zu überschreiben."""
    path = Path(__file__).parent / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


_load_env_file()

ISSUER = os.environ.get("KEYCLOAK_ISSUER") or "http://localhost:8080/realms/sap-demo"
AUDIENCE = os.environ.get("MCP_AUDIENCE") or "sap-mcp-server"
SANDBOX_API_KEY = os.environ.get("SAP_SANDBOX_API_KEY", "")
BACKEND = os.environ.get("SAP_BACKEND") or ("sandbox" if SANDBOX_API_KEY else "mock")
if BACKEND not in ("sandbox", "mock"):
    raise SystemExit(f"SAP_BACKEND muss 'sandbox' oder 'mock' sein, nicht '{BACKEND}'.")
if BACKEND == "sandbox" and not SANDBOX_API_KEY:
    raise SystemExit("SAP_BACKEND=sandbox braucht SAP_SANDBOX_API_KEY.")

SANDBOX_URL = (
    "https://sandbox.api.sap.com/s4hanacloud/sap/opu/odata/sap/"
    "API_SALES_ORDER_SRV/A_SalesOrder"
)
ORDER_FIELDS = [
    "SalesOrder",
    "SoldToParty",
    "TotalNetAmount",
    "TransactionCurrency",
    "OverallDeliveryStatus",
]

# MOCK-DATEN: frei erfundene Beispielaufträge, nur für den Betrieb ohne API-Key.
MOCK_ORDERS = [
    {"SalesOrder": "MOCK-0001", "SoldToParty": "17100001", "TotalNetAmount": "1250.00",
     "TransactionCurrency": "EUR", "OverallDeliveryStatus": "A"},
    {"SalesOrder": "MOCK-0002", "SoldToParty": "17100003", "TotalNetAmount": "980.50",
     "TransactionCurrency": "EUR", "OverallDeliveryStatus": "C"},
    {"SalesOrder": "MOCK-0003", "SoldToParty": "17100003", "TotalNetAmount": "4300.00",
     "TransactionCurrency": "EUR", "OverallDeliveryStatus": "B"},
    {"SalesOrder": "MOCK-0004", "SoldToParty": "17100002", "TotalNetAmount": "75.90",
     "TransactionCurrency": "EUR", "OverallDeliveryStatus": "A"},
]


class KeycloakTokenVerifier:
    """Prüft Keycloak-Access-Tokens (JWT, RS256) gegen die JWKS des Realms."""

    def __init__(self, issuer: str, audience: str) -> None:
        self.issuer = issuer
        self.audience = audience
        self._jwks = jwt.PyJWKClient(f"{issuer}/protocol/openid-connect/certs")

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            signing_key = self._jwks.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                audience=self.audience,
                issuer=self.issuer,
                options={"require": ["exp", "iss", "aud"]},
            )
        except Exception:
            return None  # Das SDK antwortet mit 401.
        roles = claims.get("realm_access", {}).get("roles", [])
        return AccessToken(
            token=token,
            client_id=claims.get("preferred_username", claims.get("sub", "unbekannt")),
            scopes=list(roles),
            expires_at=claims.get("exp"),
            resource=self.audience,
        )


mcp = FastMCP(
    "sap-oauth-demo",
    host="127.0.0.1",
    port=8000,
    token_verifier=KeycloakTokenVerifier(ISSUER, AUDIENCE),
    auth=AuthSettings(
        issuer_url=ISSUER,
        resource_server_url="http://127.0.0.1:8000/mcp",
        required_scopes=[],
        # Der KeycloakTokenVerifier prüft die Audience selbst (jwt.decode),
        # daher ist die SDK-eigene Resource-Prüfung abgeschaltet.
        validate_token_resource=False,
    ),
)


def _require_role(role: str) -> AccessToken:
    """Gibt das Token des aktuellen Nutzers zurück oder wirft einen Fehler (fail closed)."""
    token = get_access_token()
    if token is None:
        raise PermissionError("Keine Berechtigung: kein gültiges Token vorhanden.")
    if role not in token.scopes:
        raise PermissionError(
            f"Keine Berechtigung: Benutzer {token.client_id} hat die Rolle {role} nicht."
        )
    return token


def _fetch_orders(customer_id: str | None, top: int) -> list[dict]:
    if BACKEND == "mock":
        orders = [o for o in MOCK_ORDERS if not customer_id or o["SoldToParty"] == customer_id]
        return orders[:top]
    params = {"$top": str(top), "$select": ",".join(ORDER_FIELDS)}
    if customer_id:
        safe_id = customer_id.replace("'", "''")
        params["$filter"] = f"SoldToParty eq '{safe_id}'"
    response = requests.get(
        SANDBOX_URL,
        params=params,
        headers={"APIKey": SANDBOX_API_KEY, "Accept": "application/json"},
        timeout=30,
    )
    response.raise_for_status()
    results = response.json()["d"]["results"]
    return [{field: row.get(field) for field in ORDER_FIELDS} for row in results]


@mcp.tool()
def get_sales_orders(customer_id: str | None = None, top: int = 5) -> dict:
    """Liest Kundenaufträge. Braucht die Rolle sap_read."""
    user = _require_role("sap_read")
    top = max(1, min(top, 50))
    return {
        "acting_user": user.client_id,
        "roles": user.scopes,
        "backend": BACKEND,
        "orders": _fetch_orders(customer_id, top),
    }


@mcp.tool()
def create_sales_order(customer_id: str, material: str, quantity: float) -> dict:
    """Legt einen Kundenauftrag an (simuliert). Braucht die Rolle sap_write."""
    user = _require_role("sap_write")
    return {
        "acting_user": user.client_id,
        "simulated": True,
        "message": (
            f"Berechtigung ok. Im echten System würde der Auftrag jetzt mit dem Benutzer "
            f"{user.client_id} angelegt. Die SAP-Sandbox ist nur lesend, daher simuliert."
        ),
        "payload": {
            "SoldToParty": customer_id,
            "Material": material,
            "RequestedQuantity": quantity,
        },
    }


if __name__ == "__main__":
    print(f"MCP-Server auf http://127.0.0.1:8000/mcp (Backend: {BACKEND}, Issuer: {ISSUER})")
    mcp.run(transport="streamable-http")
