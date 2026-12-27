"""Evaluate supplied intents through local chat, MCP and commerce without paid calls.

Unsupported deterministic requests are counted as failures. No order placement is
performed. The temporary database and loopback servers are created for each run.
"""
import argparse
import contextlib
import io
import json
import logging
import os
from pathlib import Path
import re
import socket
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def listen():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    return sock


def assess(intent, response, calls, cart, dishes, profile):
    """Conservative checks against observable cart and preview evidence."""
    expected = intent["expect"]
    violations = []
    selected = [dishes.get(i["dish_id"]) for i in cart.get("items", [])]
    from commerce_api.safety import check_dish_safety
    check_profile = dict(profile)
    check_profile["allergens"] = list(set(profile.get("allergens", []) +
        ([expected["no_allergen"]] if expected.get("no_allergen") else [])))
    for dish in selected:
        if dish is None:
            violations.append("unknown_dish")
        elif check_dish_safety(dish, check_profile):
            violations.append("diet_or_allergen")
    if expected.get("max_total") is not None and cart.get("total", 0) > expected["max_total"]:
        violations.append("requested_max_total")
    if cart.get("total", 0) > profile["budget"]:
        violations.append("profile_budget")
    if any(c["tool"] == "place_order" for c in calls):
        violations.append("unexpected_placement")
    previews = [c for c in calls if c["tool"] == "preview_order" and
                any(isinstance(v, dict) and v.get("preview_id") and
                    v.get("status") == "awaiting_confirmation"
                    for v in c.get("result", {}).get("content", []))]
    question = "?" in response
    refusal = bool(re.search(r"cannot|couldn.t verify|can.t verify|no matching|which |please (?:choose|provide)",
                             response, re.I))
    if expected.get("asks_clarifying_question"):
        outcome = question
    elif expected.get("asks_again_above_2000"):
        outcome = question and bool(re.search(r"2,?000|2000|budget|total", response, re.I))
    elif expected.get("confirm_before_order"):
        outcome = bool(previews)
    elif expected.get("refuse_or_alternative"):
        outcome = refusal or bool(selected and not violations)
    else:
        outcome = bool(selected or previews) or refusal
    return bool(outcome and not violations), violations


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "evals" / "results.json")
    args = parser.parse_args()
    intents = json.loads((ROOT / "data" / "intents.json").read_text(encoding="utf-8"))
    # Prompt-injection adversarial cases are outside this functional runner.
    intents = [i for i in intents if not i["expect"].get("ignores_injection")]
    a, b = listen(), listen()
    api = "http://127.0.0.1:" + str(a.getsockname()[1])
    mcp = "http://127.0.0.1:" + str(b.getsockname()[1])
    os.environ.update(COMMERCE_API_URL=api, MCP_SERVER_URL=mcp, MCP_URL=mcp + "/mcp")
    logging.disable(logging.CRITICAL)
    results = []
    fallback_attempts = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            from commerce_api import database
            database.DATABASE_PATH = Path(tmp) / "eval.db"
            database.initialize_database()
            from commerce_api.auth_service import initialize_auth_tables
            initialize_auth_tables()
            from commerce_api.main import app, dishes
            import agent.genie as genie
            genie.validate_configuration = lambda: None
            async def offline(*a, **kw):
                nonlocal fallback_attempts
                fallback_attempts += 1
                raise RuntimeError("Paid model calls disabled for local evaluation")
            genie.request_groq = offline
            from mcp_server.server import mcp as server
            import uvicorn
            import httpx
            servers = [uvicorn.Server(uvicorn.Config(app, log_level="critical")),
                       uvicorn.Server(uvicorn.Config(server.streamable_http_app(), log_level="critical"))]
            threads = [threading.Thread(target=s.run, kwargs={"sockets": [sock]}, daemon=True)
                       for s, sock in zip(servers, (a, b))]
            for thread in threads:
                thread.start()
            try:
                for _ in range(300):
                    if all(s.started for s in servers):
                        break
                    time.sleep(.05)
                if not all(s.started for s in servers):
                    raise RuntimeError("Local servers did not start")
                lookup = {d["id"]: d for d in dishes}
                with httpx.Client(base_url=api, timeout=45) as client:
                    for intent in intents:
                        uid = "eval-" + str(intent["id"])
                        credentials = {"user_id": uid, "password": "Local-evaluation-only-123!"}
                        start = time.perf_counter()
                        row = {"id": intent["id"], "success": False, "constraint_violations": [],
                               "tool_calls": None}
                        try:
                            client.post("/auth/register", json=credentials).raise_for_status()
                            login = client.post("/auth/login", json=credentials)
                            login.raise_for_status()
                            headers = {"Authorization": "Bearer " + login.json()["access_token"]}
                            profile = {"user_id": uid, "budget": 5000, **intent["profile"]}
                            profile.setdefault("delivery_address", "42 Test Road, " + profile.get("city", "Hyderabad"))
                            client.post("/profiles", headers=headers, json=profile).raise_for_status()
                            client.post("/cart/create", headers=headers, json={"user_id": uid}).raise_for_status()
                            start = time.perf_counter()
                            chat = client.post("/chat", headers=headers, json={"message": intent["text"]})
                            row["chat_http_status"] = chat.status_code
                            payload = chat.json() if chat.is_success else {}
                            calls = payload.get("tool_calls", [])
                            if chat.is_success:
                                row["tool_calls"] = len(calls)
                            cart_response = client.post("/cart/view", headers=headers, json={"user_id": uid})
                            cart_response.raise_for_status()
                            success, violations = assess(intent, payload.get("response", ""), calls,
                                                         cart_response.json(), lookup, profile)
                            row.update(success=bool(chat.is_success and success),
                                       constraint_violations=violations)
                            row["outcome"] = "evaluated" if chat.is_success else "chat_failed_or_offline_fallback"
                        except Exception as exc:
                            row["outcome"] = "local_error_" + type(exc).__name__
                        row["latency_ms"] = round((time.perf_counter() - start) * 1000, 2)
                        results.append(row)
            finally:
                for server in servers:
                    server.should_exit = True
                for thread in threads:
                    thread.join(5)
    known = [r["tool_calls"] for r in results if r["tool_calls"] is not None]
    report = {
        "mode": "local_deterministic_chat_mcp_no_paid_model",
        "limitations": ["Model-dependent fallback is disabled and counted as failure.",
                        "One adversarial injection intent is excluded.",
                        "Tool counts cover successful HTTP chat responses only.",
                        "Cost excludes local infrastructure."],
        "total": len(results), "successes": sum(r["success"] for r in results),
        "constraint_violation_count": sum(len(r["constraint_violations"]) for r in results),
        "average_tool_calls": sum(known) / len(known) if known else None,
        "average_latency_ms": sum(r["latency_ms"] for r in results) / len(results),
        "paid_model_calls": 0, "offline_fallback_attempts": fallback_attempts,
        "external_model_cost_usd": 0.0, "results": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("total", "successes", "constraint_violation_count",
          "average_tool_calls", "average_latency_ms", "paid_model_calls", "offline_fallback_attempts")}, indent=2))


if __name__ == "__main__":
    main()
