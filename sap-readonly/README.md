# sap-readonly

MCP-Server, der SAP-Daten nur liest. Er sendet ausschließlich HTTP GET an OData-v2-Services. Es gibt bewusst kein Tool zum Anlegen oder Ändern.

## Voraussetzungen

Für Mock und Sandbox braucht es kein eigenes SAP. Für den Sandbox-Weg genügt ein kostenloser Account auf https://api.sap.com.

Für ein eigenes System:

- **SAP S/4HANA** (Cloud oder On-Premise). SAP ECC wird nicht unterstützt, weil die genutzten APIs dort fehlen. On-Premise ab Release 1909 empfohlen, ältere Releases sind ungetestet. Getestet ist der Server gegen die SAP-Sandbox (S/4HANA Cloud).
- **Aktivierte OData-v2-Services** (Transaktion `/IWFND/MAINT_SERVICE`): `API_SALES_ORDER_SRV`, `API_BUSINESS_PARTNER`, `API_PRODUCT_SRV`.
- **Gateway per HTTPS erreichbar** von dem Rechner, auf dem der Server läuft.
- **Technischer User mit Leserechten**: `S_SERVICE` für die drei Services plus Anzeigeberechtigungen für Verkaufsbelege, Geschäftspartner und Material. Die genauen Berechtigungsobjekte legt die SAP-Basis fest.
- **Anmeldung per Basic Auth** (User und Passwort). OAuth/SSO wird nicht unterstützt.

Auf dem Rechner:

- Plugin-Weg: nur [uv](https://docs.astral.sh/uv/), uv holt ein passendes Python selbst.
- Manueller Weg: **Python 3.10 oder neuer**.

## Start

Installation für Claude Desktop und den manuellen Weg: `pip install -r requirements.txt`. Beim Plugin-Weg genügt uv (siehe Einbindung).

Das Backend wird über Umgebungsvariablen gewählt (oder über eine `.env` in diesem Ordner, Vorlage: `.env.example`):

1. **Mock** (ohne Konfiguration): erfundene Beispieldaten, kein SAP nötig.
2. **Sandbox**: kostenlosen API-Key von https://api.sap.com holen und `SAP_SANDBOX_API_KEY` setzen.
3. **Eigenes S/4HANA**: `SAP_BASE_URL` (z. B. `https://host:port/sap/opu/odata/sap`), `SAP_USER` und `SAP_PASSWORD` setzen. `SAP_VERIFY_TLS=false` nur für Testsysteme.

Ist `SAP_BASE_URL` gesetzt, hat es Vorrang vor dem Sandbox-Key.

## Einbindung

Claude Desktop, `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "sap-readonly": {
      "command": "python",
      "args": ["D:/Projekte/sap-mail-agent/sap-readonly/server.py"],
      "env": { "SAP_SANDBOX_API_KEY": "" }
    }
  }
}
```

Claude Code, Option 1 (Plugin):

```
/plugin install sap-readonly --marketplace schaeberleerwin-bit/sap-mail-agent
```

Voraussetzung ist nur [uv](https://docs.astral.sh/uv/). Installation zum Beispiel mit `winget install astral-sh.uv` (Windows) bzw. `curl -LsSf https://astral.sh/uv/install.sh | sh` (macOS/Linux). Die Python-Pakete `mcp` und `requests` holt uv selbst.

Beim Aktivieren fragt Claude Code optional nach dem Sandbox-Key. Leer lassen bedeutet Beispieldaten. Später lässt sich der Key ändern über `/plugin` oder mit `claude plugin configure sap-readonly@schaeberle-digital`.

Claude Code, Option 2 (manuell):

```
claude mcp add sap-readonly -- python D:/Projekte/sap-mail-agent/sap-readonly/server.py
```

Der Ordner ist außerdem ein Claude-Code-Plugin (`.claude-plugin/plugin.json` und `.mcp.json`).

## Tools

| Tool | Zweck | Parameter |
| --- | --- | --- |
| `get_sales_orders` | Kundenaufträge, neueste zuerst, mit Lieferstatus (A nicht geliefert, B teilweise, C komplett) | `customer_id`, `top` |
| `search_business_partners` | Geschäftspartner nach Namensteil suchen | `name`, `top` |
| `search_products` | Produkte nach Beschreibung suchen | `text`, `language`, `top` |

`top` wird immer auf 1 bis 50 begrenzt.

## Ausbau

Mögliche nächste Schritte:

- Schreiben, zum Beispiel Aufträge anlegen
- Eigene RAP-Services im Z-Namespace
- Berechtigungen pro Nutzer statt eines technischen Users
- Audit-Log aller Zugriffe

Wer das für das eigene SAP braucht, meldet sich: https://schaeberle-digital.de
