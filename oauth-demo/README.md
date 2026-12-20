# OAuth Demo: Keycloak, MCP and SAP Sandbox

The demo shows that an MCP server checks the user's OAuth token on every tool call. Keycloak issues the token. What the AI may do depends on the roles of the signed-in user, not on a shared technical user.

```
Claude/MCP client --OAuth (Keycloak)--> MCP server (checks token + role) --API--> SAP Sandbox
```

## Quick start

Prerequisites: Docker, Python 3.11.

```
cd oauth-demo
pip install -r requirements.txt
docker compose up -d
```

Wait until Keycloak is running (`docker compose logs -f keycloak`, message "Running the server in development mode"). Then start the server in one terminal:

```
python mcp_server_oauth.py
```

Run the clients in a second terminal:

```
python demo_client.py anna.lesen demo-anna-2026
python demo_client.py ben.vertrieb demo-ben-2026
python demo_client.py --no-token
```

Optional: copy `.env.example` to `.env` and set `SAP_SANDBOX_API_KEY`. Without a key the server runs with mock data (`"backend": "mock"`).

## Expected output

| Call | Read orders | Create order |
|---|---|---|
| anna.lesen | ok | rejected: `Keine Berechtigung: Benutzer anna.lesen hat die Rolle sap_write nicht.` (No permission: user anna.lesen does not have the role sap_write.) |
| ben.vertrieb | ok | ok, simulated (no order number, the sandbox is read-only) |
| without token | 401 | 401 |

## Test users, local only

| User | Password | Roles |
|---|---|---|
| anna.lesen | demo-anna-2026 | sap_read |
| ben.vertrieb | demo-ben-2026 | sap_read, sap_write |

Keycloak admin: `admin` / `admin`, also for the local demo only.

## What is different in a real system

- BTP XSUAA instead of Keycloak as the identity provider.
- The user token is passed on to SAP through a destination with principal propagation (or OAuth2 token exchange).
- SAP checks the authorization itself. There is no shared technical user.

The SAP Sandbox knows no users and is accessed with an API key. For that reason the MCP server checks the role here, and order creation is only simulated.

## Optional: test with MCP Inspector

```
npx @modelcontextprotocol/inspector
```

1. Keycloak and the server must be running (see Quick start).
2. In the Inspector (tested with v2.20) choose Add Servers, Add manually: transport `streamable-http`, URL `http://127.0.0.1:8000/mcp`.
3. Open the server's Settings, section OAuth Settings, and enter the Client ID `mcp-demo-client` (no client secret, it is a public client). The redirect URI shown there (`http://localhost:6274/oauth/callback`) is already allowed in the realm.
4. Connect: the Inspector finds Keycloak via the server's protected resource metadata and opens the Keycloak login page. Sign in as `anna.lesen` or `ben.vertrieb`.
5. Under Tools, `get_sales_orders` works for both users; `create_sales_order` is rejected for `anna.lesen`.

To switch users, use Clear OAuth on the server card and sign out of Keycloak (or use a private browser window).
