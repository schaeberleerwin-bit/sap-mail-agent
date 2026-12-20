"""MCP-Server 'sap-readonly': nur lesender Zugriff auf SAP (OData v2, nur HTTP GET).

Backend per Umgebungsvariablen:
- SAP_BASE_URL gesetzt: eigenes System, Basic Auth (SAP_USER / SAP_PASSWORD)
- sonst SAP_SANDBOX_API_KEY gesetzt: SAP API Business Hub Sandbox (Header APIKey)
- sonst: Mock-Daten (frei erfunden)

Es gibt bewusst kein Tool zum Anlegen oder Ändern von Daten.
"""

import os
import re
from datetime import datetime, timezone
from pathlib import Path

import requests
from mcp.server.fastmcp import FastMCP


def _load_env_file() -> None:
    """Liest sap-readonly/.env (KEY=VALUE) in os.environ, ohne bestehende Werte zu überschreiben."""
    path = Path(__file__).parent / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


_load_env_file()

SANDBOX_BASE_URL = "https://sandbox.api.sap.com/s4hanacloud/sap/opu/odata/sap"


def _env(name: str) -> str:
    """Liefert die Umgebungsvariable, leer bei fehlendem Wert oder nicht ersetztem Platzhalter ('${...}')."""
    value = os.environ.get(name, "").strip()
    return "" if value.startswith("${") else value


BASE_URL = _env("SAP_BASE_URL").rstrip("/")
SANDBOX_API_KEY = _env("SAP_SANDBOX_API_KEY")
SAP_USER = _env("SAP_USER")
SAP_PASSWORD = _env("SAP_PASSWORD")
VERIFY_TLS = os.environ.get("SAP_VERIFY_TLS", "true").strip().lower() not in ("0", "false", "no")

if BASE_URL:
    BACKEND = "system"
elif SANDBOX_API_KEY:
    BACKEND = "sandbox"
    BASE_URL = SANDBOX_BASE_URL
else:
    BACKEND = "mock"

DELIVERY_STATUS = {"A": "nicht geliefert", "B": "teilweise geliefert", "C": "komplett geliefert"}

# MOCK-DATEN: frei erfunden, nur für den Betrieb ohne SAP-Zugang.
MOCK_ORDERS = [
    {"SalesOrder": "MOCK-0001", "SoldToParty": "17100001", "TotalNetAmount": "1250.00",
     "TransactionCurrency": "EUR", "OverallDeliveryStatus": "A", "CreationDate": "2025-03-01"},
    {"SalesOrder": "MOCK-0002", "SoldToParty": "17100003", "TotalNetAmount": "980.50",
     "TransactionCurrency": "EUR", "OverallDeliveryStatus": "C", "CreationDate": "2025-02-20"},
    {"SalesOrder": "MOCK-0003", "SoldToParty": "17100003", "TotalNetAmount": "4300.00",
     "TransactionCurrency": "EUR", "OverallDeliveryStatus": "B", "CreationDate": "2025-02-11"},
]
MOCK_PARTNERS = [
    {"BusinessPartner": "17100001", "BusinessPartnerFullName": "Beispiel Maschinenbau GmbH",
     "BusinessPartnerCategory": "2"},
    {"BusinessPartner": "17100003", "BusinessPartnerFullName": "Muster Handels AG",
     "BusinessPartnerCategory": "2"},
    {"BusinessPartner": "17100005", "BusinessPartnerFullName": "Erika Mustermann",
     "BusinessPartnerCategory": "1"},
]
MOCK_PRODUCTS = [
    {"Product": "MOCK-P1", "ProductDescription": "Hydraulikpumpe Typ A", "Language": "DE"},
    {"Product": "MOCK-P1", "ProductDescription": "Hydraulic pump type A", "Language": "EN"},
    {"Product": "MOCK-P2", "ProductDescription": "Dichtungssatz", "Language": "DE"},
    {"Product": "MOCK-P2", "ProductDescription": "Gasket set", "Language": "EN"},
]

mcp = FastMCP("sap-readonly")


def _top(top: int) -> int:
    """Begrenzt top auf 1..50."""
    try:
        return max(1, min(50, int(top)))
    except (TypeError, ValueError):
        return 10


def _esc(value: str) -> str:
    """Escaped einen String für OData-Literale (' wird zu '')."""
    return str(value).replace("'", "''")


_DATE_RE = re.compile(r"^/Date\((-?\d+)(?:[+-]\d{4})?\)/$")


def _iso(value):
    """Wandelt OData-v2-Datumswerte (/Date(<millis>)/) in YYYY-MM-DD (UTC); andere Werte bleiben unverändert."""
    if isinstance(value, str):
        match = _DATE_RE.match(value)
        if match:
            moment = datetime.fromtimestamp(int(match.group(1)) / 1000, tz=timezone.utc)
            return moment.strftime("%Y-%m-%d")
    return value


def _get(path: str, params: dict | None = None) -> list[dict]:
    """Einziger SAP-Zugriff: GET auf OData v2, liefert d.results."""
    query = {"$format": "json", **(params or {})}
    headers = {"Accept": "application/json"}
    auth = None
    if BACKEND == "sandbox":
        headers["APIKey"] = SANDBOX_API_KEY
    elif BACKEND == "system":
        auth = (SAP_USER, SAP_PASSWORD)
    response = requests.get(
        f"{BASE_URL}/{path.lstrip('/')}",
        params=query,
        headers=headers,
        auth=auth,
        verify=VERIFY_TLS,
        timeout=30,
    )
    if not response.ok:
        raise RuntimeError(f"SAP-Fehler HTTP {response.status_code}: {response.text[:300]}")
    data = response.json().get("d", {})
    rows = data.get("results", [data] if data else [])
    return [{k: _iso(v) for k, v in r.items() if k != "__metadata"} for r in rows]


@mcp.tool()
def get_sales_orders(customer_id: str | None = None, top: int = 10) -> dict:
    """Liest Kundenaufträge (nur lesend), neueste zuerst.

    Args:
        customer_id: Kundennummer (SoldToParty). Ohne Angabe werden alle Kunden berücksichtigt.
        top: Maximale Anzahl Aufträge (1 bis 50).
    """
    top = _top(top)
    if BACKEND == "mock":
        rows = [o for o in MOCK_ORDERS if not customer_id or o["SoldToParty"] == customer_id]
        rows = sorted(rows, key=lambda o: o["CreationDate"], reverse=True)[:top]
    else:
        params = {
            "$select": "SalesOrder,SoldToParty,TotalNetAmount,TransactionCurrency,"
                       "OverallDeliveryStatus,CreationDate",
            "$orderby": "CreationDate desc",
            "$top": str(top),
        }
        if customer_id:
            params["$filter"] = f"SoldToParty eq '{_esc(customer_id)}'"
        rows = _get("API_SALES_ORDER_SRV/A_SalesOrder", params)
    orders = [
        {**r, "Lieferstatus": DELIVERY_STATUS.get(r.get("OverallDeliveryStatus"), "unbekannt")}
        for r in rows
    ]
    return {"backend": BACKEND, "orders": orders}


@mcp.tool()
def search_business_partners(name: str, top: int = 10) -> dict:
    """Sucht Geschäftspartner nach Namensteil (nur lesend).

    Args:
        name: Teil des Namens (BusinessPartnerFullName).
        top: Maximale Anzahl Treffer (1 bis 50).
    """
    top = _top(top)
    if BACKEND == "mock":
        rows = [p for p in MOCK_PARTNERS if name.lower() in p["BusinessPartnerFullName"].lower()][:top]
    else:
        rows = _get("API_BUSINESS_PARTNER/A_BusinessPartner", {
            "$select": "BusinessPartner,BusinessPartnerFullName,BusinessPartnerCategory",
            "$filter": f"substringof('{_esc(name)}',BusinessPartnerFullName)",
            "$top": str(top),
        })
    return {"backend": BACKEND, "partners": rows}


@mcp.tool()
def search_products(text: str, language: str = "EN", top: int = 10) -> dict:
    """Sucht Produkte nach Beschreibungstext (nur lesend).

    Args:
        text: Teil der Produktbeschreibung.
        language: Sprachschlüssel der Beschreibung, z. B. EN oder DE.
        top: Maximale Anzahl Treffer (1 bis 50).
    """
    top = _top(top)
    if BACKEND == "mock":
        rows = [
            p for p in MOCK_PRODUCTS
            if p["Language"].upper() == language.upper()
            and text.lower() in p["ProductDescription"].lower()
        ][:top]
    else:
        rows = _get("API_PRODUCT_SRV/A_ProductDescription", {
            "$select": "Product,ProductDescription,Language",
            "$filter": f"Language eq '{_esc(language)}' and "
                       f"substringof('{_esc(text)}',ProductDescription)",
            "$top": str(top),
        })
    return {"backend": BACKEND, "products": rows}


if __name__ == "__main__":
    mcp.run(transport="stdio")
