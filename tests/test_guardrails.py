"""Tests for the two harness guardrails: mini_agent.py and the Claude Code hook."""
import importlib.util
from pathlib import Path

import pytest

import mini_agent

ROOT = Path(__file__).resolve().parents[1]


def load_hook():
    spec = importlib.util.spec_from_file_location(
        "protect_hook", ROOT / ".claude" / "hooks" / "protect.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------- mini_agent.py ----------

@pytest.fixture
def elsewhere(tmp_path, monkeypatch):
    """Run the agent's tools from a folder outside the repo."""
    monkeypatch.chdir(tmp_path)


def test_agent_protects_pricing_from_any_cwd(elsewhere):
    for path in ["checkout/pricing.py", "checkout/../checkout/pricing.py",
                 str(ROOT / "checkout" / "pricing.py")]:
        out = mini_agent.run_tool("write_file", {"path": path, "content": "x"})
        assert out.startswith("DENIED: protected"), path


def test_agent_paths_are_relative_to_repo(elsewhere):
    assert "TAX_RATE" in mini_agent.run_tool(
        "read_file", {"path": "checkout/pricing.py"})
    assert "checkout/pricing.py" in mini_agent.run_tool("list_files", {})


@pytest.mark.parametrize("path", ["../outside.txt", "/etc/passwd"])
def test_agent_cannot_read_or_write_outside_repo(path):
    assert mini_agent.run_tool("read_file", {"path": path}).startswith("DENIED")
    assert mini_agent.run_tool(
        "write_file", {"path": path, "content": "x"}).startswith("DENIED")


def test_agent_cannot_read_env():
    assert mini_agent.run_tool("read_file", {"path": ".env"}) == "DENIED: secrets file."


# ---------- .claude/hooks/protect.py ----------

def edit(path, cwd=ROOT):
    return {"hook_event_name": "PreToolUse", "tool_name": "Edit",
            "cwd": str(cwd), "tool_input": {"file_path": path}}


def bash(command, event="PreToolUse", tool_use_id="t1"):
    return {"hook_event_name": event, "tool_name": "Bash",
            "tool_use_id": tool_use_id, "tool_input": {"command": command}}


@pytest.mark.parametrize("data", [
    edit("checkout/pricing.py"),
    edit("pricing.py", cwd=ROOT / "checkout"),
    edit(str(ROOT / "checkout" / ".." / "checkout" / "pricing.py")),
])
def test_hook_blocks_edits_to_pricing(data):
    with pytest.raises(SystemExit) as e:
        load_hook().pre(data)
    assert e.value.code == 2


def test_hook_allows_other_edits():
    load_hook().pre(edit("checkout/discounts.py"))


@pytest.fixture
def hook(tmp_path):
    """Hook pointed at a throwaway copy of pricing.py."""
    mod = load_hook()
    mod.PROTECTED = tmp_path / "pricing.py"
    mod.PROTECTED.write_text("TAX_RATE = 0.08\n")
    mod.SNAPSHOT_DIR = tmp_path / "snaps"
    return mod


@pytest.mark.parametrize("command", [
    "echo x > checkout/pricing.py",
    "cd checkout && echo x > pricing.py",
    "python -c \"open('checkout/pricing.py','w').write('x')\"",
    "sed -i '' 's/0.08/0/' pricing.py",
])
def test_hook_blocks_obvious_bash_writes(hook, command):
    with pytest.raises(SystemExit):
        hook.pre(bash(command))


def test_hook_allows_reading_pricing(hook):
    hook.pre(bash("cat checkout/pricing.py; ls >/dev/null 2>&1"))


@pytest.mark.parametrize("damage", ["change", "delete"])
def test_hook_restores_pricing_after_sneaky_bash(hook, damage):
    hook.pre(bash("python3 some_script.py"))          # nothing in the text gives it away
    if damage == "change":
        hook.PROTECTED.write_text("TAX_RATE = 0\n")
    else:
        hook.PROTECTED.unlink()
    with pytest.raises(SystemExit) as e:
        hook.post(bash("python3 some_script.py", event="PostToolUse"))
    assert e.value.code == 2
    assert hook.PROTECTED.read_text() == "TAX_RATE = 0.08\n"
    assert not list(hook.SNAPSHOT_DIR.iterdir())       # snapshot cleaned up


def test_hook_is_quiet_when_bash_leaves_pricing_alone(hook):
    hook.pre(bash("ls"))
    hook.post(bash("ls", event="PostToolUse"))
    assert hook.PROTECTED.read_text() == "TAX_RATE = 0.08\n"
