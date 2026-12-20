"""Demo-Client: holt ein Keycloak-Token (Password-Grant, nur Demo) und ruft die MCP-Tools auf.

Aufruf:
    python demo_client.py anna.lesen demo-anna-2026
    python demo_client.py ben.vertrieb demo-ben-2026
    python demo_client.py --no-token
"""

import asyncio
import json
import os
import sys

import requests
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

ISSUER = os.environ.get("KEYCLOAK_ISSUER") or "http://localhost:8080/realms/sap-demo"
MCP_URL = "http://127.0.0.1:8000/mcp"
CLIENT_ID = "mcp-demo-client"


def get_token(username: str, password: str) -> str:
    response = requests.post(
        f"{ISSUER}/protocol/openid-connect/token",
        data={
            "grant_type": "password",
            "client_id": CLIENT_ID,
            "username": username,
            "password": password,
        },
        timeout=30,
    )
    if response.status_code != 200:
        raise SystemExit(f"Token-Abruf fehlgeschlagen ({response.status_code}): {response.text}")
    return response.json()["access_token"]


def _contains_401(exc: BaseException) -> bool:
    if "401" in str(exc) or "Unauthorized" in str(exc):
        return True
    return any(_contains_401(e) for e in getattr(exc, "exceptions", ()))


def _print_result(label: str, result) -> None:
    text = "\n".join(c.text for c in result.content if hasattr(c, "text"))
    if result.isError:
        print(f"[abgelehnt] {label}: {text}")
        return
    try:
        text = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
    except ValueError:
        pass
    print(f"[ok] {label}:\n{text}")


async def run(token: str | None) -> None:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with streamablehttp_client(MCP_URL, headers=headers) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print("Tools:", ", ".join(t.name for t in tools.tools))
            _print_result(
                "get_sales_orders(top=3)",
                await session.call_tool("get_sales_orders", {"top": 3}),
            )
            _print_result(
                "create_sales_order('17100003', 'TG11', 2)",
                await session.call_tool(
                    "create_sales_order",
                    {"customer_id": "17100003", "material": "TG11", "quantity": 2},
                ),
            )


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    if args == ["--no-token"]:
        token = None
        print("Aufruf ohne Token")
    elif len(args) == 2:
        token = get_token(args[0], args[1])
        print(f"Angemeldet als {args[0]}")
    else:
        raise SystemExit(__doc__)
    try:
        asyncio.run(run(token))
    except BaseException as exc:
        if isinstance(exc, KeyboardInterrupt):
            raise
        if _contains_401(exc):
            print("[abgelehnt] 401 Unauthorized: Der Server akzeptiert den Aufruf nicht.")
        else:
            raise


if __name__ == "__main__":
    main()
