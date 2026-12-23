"""MCP sunucusu: protokol (iki dönem) ve araçlar."""

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from backend.app import mcp_server
from backend.app.mcp_server import META, call_tool, serve

ROOT = Path(__file__).resolve().parents[1]
MODERN = {META + "protocolVersion": "2026-07-28", META + "clientCapabilities": {}}


@pytest.fixture
def project(tmp_path):
    (tmp_path / "repo.py").write_text("def save(order):\n    return order\n", encoding="utf-8")
    (tmp_path / "service.py").write_text(
        "from repo import save\n\n\ndef place(order):\n    return save(order)\n", encoding="utf-8")
    (tmp_path / "test_service.py").write_text(
        "from service import place\n\n\ndef test_place():\n    assert place(1)\n", encoding="utf-8")
    return tmp_path


def rpc(*messages):
    """Mesajları sunucuya verir; yanıtları kimliğe göre döndürür."""
    lines = [m if isinstance(m, str) else json.dumps({"jsonrpc": "2.0", **m}) for m in messages]
    out = io.BytesIO()
    serve(io.BytesIO(("\n".join(lines) + "\n").encode()), out)
    return {r["id"]: r for r in map(json.loads, out.getvalue().splitlines())}


def result_of(response):
    assert response["isError"] is False, response["content"][0]["text"]
    return json.loads(response["content"][0]["text"])


def test_legacy_handshake_lists_and_calls_tools(project):
    replies = rpc(
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}}},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "ping"},
        {"id": 4, "method": "tools/call",
         "params": {"name": "impact_of", "arguments": {"project": str(project), "target": "save"}}},
    )
    assert set(replies) == {1, 2, 3, 4}  # bildirime yanıt yok
    assert replies[1]["result"]["protocolVersion"] == "2025-06-18"
    assert {t["name"] for t in replies[2]["result"]["tools"]} == set(mcp_server.TOOLS)
    assert replies[3]["result"] == {}
    assert result_of(replies[4]["result"])["target"] == "repo.py::save"


def test_modern_requests_need_no_handshake():
    replies = rpc(
        {"id": 1, "method": "server/discover", "params": {"_meta": MODERN}},
        {"id": 2, "method": "tools/list", "params": {"_meta": MODERN}},
    )
    assert replies[1]["result"]["supportedVersions"] == ["2026-07-28"]
    assert replies[1]["result"]["resultType"] == "complete"
    assert replies[2]["result"]["tools"]


@pytest.mark.parametrize(("message", "code"), [
    ({"id": 1, "method": "tools/list"}, -32602),  # ne el sıkışma ne _meta
    ({"id": 1, "method": "tools/list",
      "params": {"_meta": {**MODERN, META + "protocolVersion": "1900-01-01"}}}, -32022),
    ({"id": 1, "method": "nope", "params": {"_meta": MODERN}}, -32601),
    ({"id": 1, "method": "tools/call", "params": {"_meta": MODERN, "name": "nope"}}, -32602),
])
def test_protocol_errors(message, code):
    assert rpc(message)[1]["error"]["code"] == code


def test_broken_line_does_not_stop_the_server():
    replies = rpc("{bozuk", {"id": 1, "method": "ping"})
    assert replies[None]["error"]["code"] == -32700
    assert replies[1]["result"] == {}


def test_impact_reports_callers_chain_and_tests(project):
    result = result_of(call_tool("impact_of", {"project": str(project), "target": "save"}))
    first = result["affected"][0]
    assert first["id"] == "service.py::place"
    assert first["because"] == "service.py::place <- repo.py::save"
    assert result["tests_to_run"] == ["test_service.py"]


def test_local_folder_is_reparsed_after_an_edit(project):
    args = {"project": str(project), "target": "save"}
    before = result_of(call_tool("impact_of", args))["affected_count"]
    (project / "api.py").write_text(
        "from service import place\n\n\ndef handler():\n    return place(2)\n", encoding="utf-8")
    assert result_of(call_tool("impact_of", args))["affected_count"] > before


def test_ambiguous_and_unknown_targets_are_explained(project):
    (project / "other.py").write_text("def save():\n    pass\n", encoding="utf-8")
    ambiguous = call_tool("impact_of", {"project": str(project), "target": "save"})
    assert ambiguous["isError"] and "other.py::save" in ambiguous["content"][0]["text"]
    unknown = call_tool("impact_of", {"project": str(project), "target": "yok_boyle_bir_sey"})
    assert unknown["isError"] and "find_symbols" in unknown["content"][0]["text"]


def test_overview_search_and_bad_arguments(project):
    overview = result_of(call_tool("analyze_project", {"project": str(project)}))
    assert overview["counts"]["file"] == 3
    found = result_of(call_tool("find_symbols", {"project": str(project), "query": "plac"}))
    assert "service.py::place" in [m["id"] for m in found["matches"]]
    assert call_tool("impact_of", {"project": str(project)})["isError"]
    assert call_tool("change_impact", {"project": str(project), "base": "main"})["isError"]


def test_real_process_keeps_stdout_clean(project):
    """Alt süreç olarak: stdout'ta yalnızca JSON-RPC, göreli '.' istemcinin klasörü."""
    messages = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {}}},
        {"id": 2, "method": "tools/call",
         "params": {"name": "impact_of", "arguments": {"project": ".", "target": "save"}}},
    ]
    stdin = "".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages)
    done = subprocess.run([sys.executable, str(ROOT / "codemap_mcp.py")], input=stdin.encode(),
                          capture_output=True, cwd=project, timeout=60, check=True)
    replies = [json.loads(line) for line in done.stdout.splitlines()]
    assert [r["id"] for r in replies] == [1, 2]
    assert result_of(replies[1]["result"])["target"] == "repo.py::save"
