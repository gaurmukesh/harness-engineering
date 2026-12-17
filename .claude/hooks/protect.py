"""Claude Code hook that keeps protected files unchanged.

Protected:
- checkout/pricing.py           owned by finance
- CLAUDE.md, everything in .claude/, and ~/.claude/settings*.json
                                the agent's own guardrails: an agent must not be
                                able to switch off its own lock

Two layers:
1. PreToolUse blocks Edit/Write/MultiEdit whose real (resolved) path is
   protected, and Bash commands that plainly write to a protected file.
2. A shell command can write a file in endless ways (scripts, python -c,
   cd + relative path...), so text matching can never be complete. Before each
   Bash call we snapshot the protected files; after it (PostToolUse) we compare,
   put back anything changed or deleted, remove new files in .claude/, and
   report it.
"""
import filecmp, json, re, shutil, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT_DIR = Path(tempfile.gettempdir()) / "claude-protect-snapshots"

PRICING_MSG = ("BLOCKED: checkout/pricing.py is owned by finance. "
               "Put the logic in checkout/discounts.py or checkout/checkout.py.")
HARNESS_MSG = ("BLOCKED: .claude/ and CLAUDE.md are the agent's own guardrails. "
               "Ask the user to make this change.")

# Claude Code itself writes this file (e.g. "always allow" answers), so it is
# blocked for the agent's tools but not snapshot-restored.
NOT_RESTORED = {"settings.local.json"}

# Lowercase text in a command that means it touches a protected file.
MENTIONS = [("pricing.py", PRICING_MSG), ("claude.md", HARNESS_MSG),
            (".claude", HARNESS_MSG)]
WRITE_HINTS = re.compile(
    r"\b(sed|tee|mv|cp|rm|truncate|dd|perl|ln|install|rsync|patch|chmod|touch|unlink)\b"
    r"|open\(|\.write|write_text|write_bytes"
    r"|>\s*\S*(pricing\.py|claude\.md|\.claude)")   # redirect into a protected file


def block(msg):
    print(msg, file=sys.stderr)
    sys.exit(2)


def protected_reason(path):
    """Why path is protected, or None. Case-insensitive: macOS treats
    CLAUDE.md and claude.md as the same file."""
    p = str(path).lower()
    root = str(ROOT).lower()
    home = str(Path.home() / ".claude").lower()
    if p == root + "/checkout/pricing.py":
        return PRICING_MSG
    if (p in (root + "/claude.md", root + "/.claude")
            or p.startswith(root + "/.claude/")
            or p in (home + "/settings.json", home + "/settings.local.json")):
        return HARNESS_MSG
    return None


def bash_reason(command):
    c = command.lower()
    if not WRITE_HINTS.search(c):
        return None
    for text, msg in MENTIONS:
        if text in c:
            return msg
    return None


def watched_files():
    """Protected files inside the repo that exist now, keyed by relative path."""
    files = [ROOT / "checkout" / "pricing.py", ROOT / "CLAUDE.md"]
    claude_dir = ROOT / ".claude"
    if claude_dir.is_dir():
        files += [p for p in claude_dir.rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts
                  and p.name not in NOT_RESTORED]
    return {p.relative_to(ROOT).as_posix(): p for p in files if p.is_file()}


def snapshot_dir(data):
    key = re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("tool_use_id") or "last"))
    return SNAPSHOT_DIR / key


def pre(data):
    tool = data.get("tool_name")
    tool_input = data.get("tool_input", {})
    if tool in ("Edit", "Write", "MultiEdit") and tool_input.get("file_path"):
        cwd = Path(data.get("cwd") or ROOT)
        reason = protected_reason((cwd / tool_input["file_path"]).resolve())
        if reason:
            block(reason)
    if tool == "Bash":
        reason = bash_reason(tool_input.get("command", ""))
        if reason:
            block(reason)
        snap = snapshot_dir(data)
        shutil.rmtree(snap, ignore_errors=True)
        files = watched_files()
        for rel, path in files.items():
            dest = snap / "files" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
        snap.mkdir(parents=True, exist_ok=True)
        (snap / "manifest.json").write_text(json.dumps(sorted(files)))


def post(data):
    if data.get("tool_name") != "Bash":
        return
    snap = snapshot_dir(data)
    manifest = snap / "manifest.json"
    if not manifest.exists():
        return
    try:
        before = json.loads(manifest.read_text())
        changed = []
        for rel in before:
            saved, live = snap / "files" / rel, ROOT / rel
            if not live.is_file() or not filecmp.cmp(saved, live, shallow=False):
                live.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(saved, live)
                changed.append(rel)
        for rel in sorted(set(watched_files()) - set(before)):
            (ROOT / rel).unlink()
            changed.append(rel)
        if changed:
            msg = PRICING_MSG if changed == ["checkout/pricing.py"] else HARNESS_MSG
            block(f"BLOCKED: that command changed protected files, so they were "
                  f"restored: {', '.join(changed)}. " + msg.split(". ", 1)[1])
    finally:
        shutil.rmtree(snap, ignore_errors=True)


def main():
    data = json.load(sys.stdin)
    if data.get("hook_event_name") == "PostToolUse":
        post(data)
    else:
        pre(data)


if __name__ == "__main__":
    main()
