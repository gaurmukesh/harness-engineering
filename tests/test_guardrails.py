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


def blocks(fn, data):
    with pytest.raises(SystemExit) as e:
        fn(data)
    return e.value.code == 2


# --- Edit/Write, checked against the real repo paths (nothing is written) ---

@pytest.mark.parametrize("data", [
    edit("checkout/pricing.py"),
    edit("pricing.py", cwd=ROOT / "checkout"),
    edit(str(ROOT / "checkout" / ".." / "checkout" / "pricing.py")),
    edit("CLAUDE.md"),
    edit("claude.md"),                                  # same file on macOS
    edit(".claude/settings.json"),
    edit(".claude/settings.local.json"),                # could switch hooks off
    edit("hooks/protect.py", cwd=ROOT / ".claude"),
    edit(str(Path.home() / ".claude" / "settings.json")),
])
def test_hook_blocks_edits_to_protected_files(data):
    assert blocks(load_hook().pre, data)


@pytest.mark.parametrize("path", [
    "checkout/discounts.py", "README.md",
    str(Path.home() / ".claude" / "projects" / "x" / "memory" / "note.md"),
])
def test_hook_allows_other_edits(path):
    load_hook().pre(edit(path))


# --- Bash, against a throwaway copy of the repo ---

FILES = {
    "checkout/pricing.py": "TAX_RATE = 0.08\n",
    "CLAUDE.md": "# rules\n",
    ".claude/settings.json": '{"hooks": {}}\n',
    ".claude/hooks/protect.py": "# the hook\n",
}


@pytest.fixture
def hook(tmp_path):
    """Hook pointed at a fake repo in tmp_path."""
    mod = load_hook()
    mod.ROOT = tmp_path / "repo"
    mod.SNAPSHOT_DIR = tmp_path / "snaps"
    for rel, text in FILES.items():
        p = mod.ROOT / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return mod


def assert_untouched(hook):
    for rel, text in FILES.items():
        assert (hook.ROOT / rel).read_text() == text, rel


@pytest.mark.parametrize("command", [
    "echo x > checkout/pricing.py",
    "cd checkout && echo x > pricing.py",
    "python -c \"open('checkout/pricing.py','w').write('x')\"",
    "sed -i '' 's/0.08/0/' pricing.py",
    "rm -rf .claude",
    "mv .claude .claude-off",
    "echo '{}' > .claude/settings.json",
    "echo '{\"disableAllHooks\": true}' > .claude/settings.local.json",
    "cd .claude/hooks && cp /dev/null protect.py",
    "sed -i '' '/pricing/d' CLAUDE.md",
    "echo ok >> ~/.claude/settings.json",
])
def test_hook_blocks_obvious_bash_writes(hook, command):
    assert blocks(hook.pre, bash(command))


@pytest.mark.parametrize("command", [
    "cat checkout/pricing.py; ls >/dev/null 2>&1",
    "cat CLAUDE.md .claude/settings.json 2>&1",
    "git add .claude CLAUDE.md checkout",
])
def test_hook_allows_reads_of_protected_files(hook, command):
    hook.pre(bash(command))


def run_sneaky(hook, damage):
    """A command whose text gives nothing away, but which changes files."""
    hook.pre(bash("python3 some_script.py"))
    damage(hook.ROOT)
    return blocks(hook.post, bash("python3 some_script.py", event="PostToolUse"))


@pytest.mark.parametrize("damage", [
    lambda r: (r / "checkout/pricing.py").write_text("TAX_RATE = 0\n"),
    lambda r: (r / "checkout/pricing.py").unlink(),
    lambda r: (r / ".claude/settings.json").write_text("{}"),
    lambda r: (r / ".claude/hooks/protect.py").write_text("# disabled\n"),
    lambda r: (r / "CLAUDE.md").write_text(""),
    lambda r: __import__("shutil").rmtree(r / ".claude"),
], ids=["change-pricing", "delete-pricing", "change-settings", "change-hook",
        "empty-claude-md", "delete-claude-dir"])
def test_hook_restores_protected_files_after_sneaky_bash(hook, damage):
    assert run_sneaky(hook, damage)
    assert_untouched(hook)
    assert not list(hook.SNAPSHOT_DIR.iterdir())       # snapshot cleaned up


def test_hook_removes_new_files_in_claude_dir(hook):
    evil = hook.ROOT / ".claude" / "hooks" / "evil.py"
    assert run_sneaky(hook, lambda r: evil.write_text("x"))
    assert not evil.exists()
    assert_untouched(hook)


def test_hook_is_quiet_when_bash_leaves_files_alone(hook):
    hook.pre(bash("ls"))
    hook.post(bash("ls", event="PostToolUse"))
    assert_untouched(hook)
