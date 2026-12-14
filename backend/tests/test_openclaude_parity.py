"""OpenClaude-parity: skill frontmatter, invoked-skill preservation, and
structured agent-definition fields (schema v1, backwards compatible)."""

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import agents as agents_mod
from app import main as main_mod
from app.main import app

LOCAL_CLIENT = ("127.0.0.1", 50001)


def _layout(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    home = tmp_path / "home"
    monkeypatch.setenv("COMMAND_CENTRE_OPENCODE_WORKSPACE", str(ws))
    monkeypatch.setenv("COMMAND_CENTRE_ADMIN_DIR", str(tmp_path / "admin"))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return ws, home


def test_skill_frontmatter_full_parses_openclaude_fields():
    text = (
        "---\n"
        "name: gamma\n"
        "description: Gamma skill\n"
        "when_to_use: Use when testing\n"
        "allowed-tools: read, bash\n"
        "disallowed-tools: [purchase]\n"
        "model: inherit\n"
        "effort: high\n"
        "context: fork\n"
        "user-invocable: false\n"
        "disable-model-invocation: true\n"
        "paths: src/**, docs/*.md\n"
        "---\n\n"
        "Gamma body.\n"
    )
    full = agents_mod._skill_frontmatter_full(text)
    assert full["name"] == "gamma"
    assert full["when_to_use"] == "Use when testing"
    assert full["allowed_tools"] == ["read", "bash"]
    assert full["disallowed_tools"] == ["purchase"]
    assert full["model"] == "inherit"
    assert full["effort"] == "high"
    assert full["context"] == "fork"
    assert full["user_invocable"] is False
    assert full["disable_model_invocation"] is True
    assert full["paths"] == ["src/**", "docs/*.md"]
    # Backwards-compatible two-field helper still works.
    assert agents_mod._skill_frontmatter(text) == ("gamma", "Gamma skill")
    assert agents_mod._skill_body(text).strip() == "Gamma body."


def test_skills_list_exposes_fields_and_defaults(tmp_path, monkeypatch):
    ws, home = _layout(tmp_path, monkeypatch)
    beta = home / ".config" / "opencode" / "skills" / "beta"
    beta.mkdir(parents=True)
    (beta / "SKILL.md").write_text(
        "---\nname: beta\ndescription: Beta skill\nwhen_to_use: Beta times\n"
        "allowed-tools: read\ndisable-model-invocation: true\n---\n\nBeta body.\n",
        encoding="utf-8")
    alpha = ws / "tenant" / "shared" / ".opencode" / "skills" / "alpha"
    alpha.mkdir(parents=True)
    (alpha / "SKILL.md").write_text(
        "---\nname: alpha\ndescription: Alpha skill\n---\n\nAlpha body.\n", encoding="utf-8")

    by_name = {s["name"]: s for s in agents_mod._t3_skills_list("tenant", "shared")}
    assert by_name["beta"]["whenToUse"] == "Beta times"
    assert by_name["beta"]["allowedTools"] == ["read"]
    assert by_name["beta"]["disableModelInvocation"] is True
    assert by_name["beta"]["scope"] == "global"
    assert by_name["alpha"]["userInvocable"] is True
    assert by_name["alpha"]["disableModelInvocation"] is False


def test_invoked_skills_record_load_and_preload(tmp_path, monkeypatch):
    ws, _home = _layout(tmp_path, monkeypatch)
    gamma = ws / "tenant" / "shared" / ".opencode" / "skills" / "gamma"
    gamma.mkdir(parents=True)
    (gamma / "SKILL.md").write_text(
        "---\nname: gamma\ndescription: Gamma\n---\n\nGamma secret body.\n", encoding="utf-8")

    merged = agents_mod.record_invoked_skills("tenant", "shared", "agent-1", ["Gamma", "gamma"])
    assert merged == ["gamma"]
    agents_mod.record_invoked_skills("tenant", "shared", "agent-1", ["delta"])
    assert agents_mod.load_invoked_skills("tenant", "shared", "agent-1") == ["gamma", "delta"]
    # A different agent does not inherit another agent's invoked skills.
    assert agents_mod.load_invoked_skills("tenant", "shared", "agent-2") == []

    block = agents_mod._preload_skill_block("tenant", "shared", ["gamma", "delta"])
    assert "Preloaded skill $gamma" in block
    assert "Gamma secret body." in block
    assert "delta" not in block


def test_structured_agent_fields_defaults():
    fields = main_mod._structured_agent_fields({})
    assert fields["tools"] == []
    assert fields["disallowed_tools"] == []
    assert fields["mcp_servers"] == []
    assert fields["skills"] == []
    assert fields["effort"] is None
    assert fields["permission_mode"] == "inherit"
    assert fields["memory_scope"] == "none"
    assert fields["isolation"] == "none"
    assert fields["background"] is False
    assert fields["max_turns"] is None
    assert fields["when_to_use"] == ""


def test_structured_agent_fields_valid_full_spec():
    fields = main_mod._structured_agent_fields({
        "tools": ["read", "bash"],
        "disallowed_tools": ["purchase"],
        "mcp_servers": ["hivedeck"],
        "skills": ["Gamma"],
        "effort": "High",
        "permission_mode": "auto",
        "memory_scope": "project",
        "isolation": "worktree",
        "background": True,
        "max_turns": 10,
        "when_to_use": "Use for\ntests",
    })
    assert fields["tools"] == ["read", "bash"]
    assert fields["skills"] == ["gamma"]
    assert fields["effort"] == "high"
    assert fields["max_turns"] == 10
    assert fields["when_to_use"] == "Use for tests"


@pytest.mark.parametrize("spec", [
    {"effort": "ultracode"},
    {"effort": "turbo"},
    {"effort": True},
    {"max_turns": 0},
    {"max_steps": True},
    {"tools": ["read"], "disallowed_tools": ["READ"]},
    {"mcp_servers": ["bad name!"]},
    {"skills": "alpha"},
    {"permission_mode": "whatever"},
    {"background": "yes"},
    {"memory_scope": "global"},
])
def test_structured_agent_fields_reject_invalid(spec):
    with pytest.raises(HTTPException) as exc:
        main_mod._structured_agent_fields(spec)
    assert exc.value.status_code == 422


def test_write_agent_skill_structured_frontmatter(tmp_path, monkeypatch):
    _ws, _home = _layout(tmp_path, monkeypatch)
    spec = {
        "id": "built-parity1",
        "name": "Parity Agent",
        "description": "Line one\ninjected: evil",
        "instructions": "Do the parity thing.",
        "tenant_id": "tenant",
        "owner_email": "shared",
        "tools": ["read"],
        "disallowed_tools": ["purchase"],
        "mcp_servers": ["hivedeck"],
        "skills": ["gamma"],
        "effort": "high",
        "model": "ollama/qwen3.5:2b",
        "max_turns": 10,
        "when_to_use": "Use for tests",
        "permission_mode": "auto",
        "memory_scope": "project",
        "isolation": "worktree",
        "background": True,
    }
    main_mod._write_agent_skill(spec)
    path = main_mod._agent_skill_path(spec)
    text = path.read_text(encoding="utf-8")
    full = agents_mod._skill_frontmatter_full(text)
    assert full["description"] == "Line one injected: evil"
    assert full["allowed_tools"] == ["read"]
    assert full["disallowed_tools"] == ["purchase"]
    assert full["effort"] == "high"
    assert full["model"] == "ollama/qwen3.5:2b"
    assert full["when_to_use"] == "Use for tests"
    assert "Disallowed tools: purchase" in text
    assert "MCP servers: hivedeck" in text
    assert "Preloaded skills: gamma" in text
    assert "maxTurns=10" in text
    assert "Isolation: worktree" in text


def test_build_agent_endpoint_structured_fields(tmp_path, monkeypatch):
    from app import auth

    _layout(tmp_path, monkeypatch)
    monkeypatch.setattr(auth, "GATEWAY_TOKEN", "test-gateway-secret")
    headers = {
        "x-hivedeck-gateway-token": "test-gateway-secret",
        "x-hivedeck-user-email": "owner@example.com",
        "x-hivedeck-user-role": "owner",
    }
    payload = {
        "schema_version": 1,
        "action": "build_agent",
        "agent": {
            "name": "Parity Build Agent",
            "provider": "opencode",
            "description": "Built via endpoint",
            "instructions": "Do things.",
            "tools": ["read"],
            "disallowed_tools": ["purchase"],
            "skills": ["gamma"],
            "mcp_servers": ["hivedeck"],
            "effort": "high",
            "max_turns": 5,
            "permission_mode": "auto",
            "isolation": "worktree",
        },
    }
    with TestClient(app, client=LOCAL_CLIENT, headers=headers) as client:
        resp = client.post("/api/agents/build", json=payload)
        assert resp.status_code == 202, resp.text
        spec = main_mod._AGENT_SPECS[resp.json()["id"]]
        assert spec["disallowed_tools"] == ["purchase"]
        assert spec["skills"] == ["gamma"]
        assert spec["mcp_servers"] == ["hivedeck"]
        assert spec["effort"] == "high"
        assert spec["max_turns"] == 5
        assert spec["enabled"] is False

        bad = {**payload, "agent": {**payload["agent"], "name": "Bad Effort Agent", "effort": "ultracode"}}
        assert client.post("/api/agents/build", json=bad).status_code == 422
