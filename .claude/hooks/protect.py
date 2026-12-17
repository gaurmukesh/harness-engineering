"""Claude Code hook that keeps checkout/pricing.py unchanged.

Two layers:
1. PreToolUse blocks Edit/Write/MultiEdit whose real (resolved) path is
   pricing.py, and Bash commands that plainly write to it.
2. A shell command can write a file in endless ways (scripts, python -c,
   cd + relative path...), so text matching can never be complete. Before each
   Bash call we snapshot pricing.py; after it (PostToolUse) we compare, and if
   the command changed it we put the snapshot back and report it.
"""
import json, re, shutil, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROTECTED = (ROOT / "checkout" / "pricing.py").resolve()
SNAPSHOT_DIR = Path(tempfile.gettempdir()) / "claude-protect-snapshots"
HINT = "Put the logic in checkout/discounts.py or checkout/checkout.py."
MSG = "BLOCKED: checkout/pricing.py is owned by finance. " + HINT

# Write-like commands, or a redirect whose target is pricing.py.
WRITE_HINTS = re.compile(
    r"\b(sed|tee|mv|cp|rm|truncate|dd|perl|ln|install|rsync|patch)\b"
    r"|open\(|\.write|write_text|>\s*\S*pricing\.py")


def block(msg=MSG):
    print(msg, file=sys.stderr)
    sys.exit(2)


def edit_targets_protected(data):
    path = data.get("tool_input", {}).get("file_path")
    if not path:
        return False
    cwd = Path(data.get("cwd") or ROOT)
    return (cwd / path).resolve() == PROTECTED


def bash_writes_protected(command):
    return "pricing.py" in command and bool(WRITE_HINTS.search(command))


def snapshot_path(data):
    key = re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("tool_use_id") or "last"))
    return SNAPSHOT_DIR / f"pricing-{key}.py"


def pre(data):
    tool = data.get("tool_name")
    if tool in ("Edit", "Write", "MultiEdit") and edit_targets_protected(data):
        block()
    if tool == "Bash":
        if bash_writes_protected(data.get("tool_input", {}).get("command", "")):
            block()
        if PROTECTED.exists():
            SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(PROTECTED, snapshot_path(data))


def post(data):
    if data.get("tool_name") != "Bash":
        return
    snap = snapshot_path(data)
    if not snap.exists():
        return
    try:
        changed = (not PROTECTED.exists()
                   or PROTECTED.read_bytes() != snap.read_bytes())
        if changed:
            shutil.copyfile(snap, PROTECTED)
            block("BLOCKED: that command changed checkout/pricing.py "
                  "(owned by finance), so it was restored. " + HINT)
    finally:
        snap.unlink(missing_ok=True)


def main():
    data = json.load(sys.stdin)
    if data.get("hook_event_name") == "PostToolUse":
        post(data)
    else:
        pre(data)


if __name__ == "__main__":
    main()
