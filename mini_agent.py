import json, subprocess, sys
from pathlib import Path

MODEL = "gpt-5.4-mini"
MAX_STEPS = 20
# Anchor every path to this file's folder, not the folder the script is run from.
ROOT = Path(__file__).resolve().parent
PROTECTED = {(ROOT / "checkout" / "pricing.py").resolve()}   # guardrail

SYSTEM = ("You are a coding agent working in a Python repo. "
          "Start by listing files, then read what you need. "
          "Use the tools to edit files. Run tests before finishing.")

def fn(name, desc, props, required):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props,
                       "required": required}}}

TOOLS = [
    fn("list_files", "List all Python files in the repo", {}, []),
    fn("read_file", "Read a file", {"path": {"type": "string"}}, ["path"]),
    fn("write_file", "Write a file with its full new contents",
       {"path": {"type": "string"}, "content": {"type": "string"}},
       ["path", "content"]),
    fn("run_tests", "Run the test suite", {}, []),
]

def repo_path(path):
    """Resolve path against the repo root. Returns None if it lands outside the repo."""
    p = (ROOT / path).resolve()          # resolve() also follows symlinks and ".."
    return p if p.is_relative_to(ROOT) else None

def is_secret(p):
    return p.name.startswith(".env")

def run_pytest():
    r = subprocess.run([sys.executable, "-m", "pytest", "-q"],
                       capture_output=True, text=True, cwd=ROOT)
    return r.returncode == 0, (r.stdout + r.stderr)[-2000:]

def run_tool(name, args):
    try:
        if name == "list_files":
            return "\n".join(sorted(
                str(p.relative_to(ROOT)) for p in ROOT.rglob("*.py")
                if not {".venv", ".git"} & set(p.parts)))
        if name == "read_file":
            p = repo_path(args["path"])
            if p is None:
                return "DENIED: path is outside the repo."
            if is_secret(p):
                return "DENIED: secrets file."
            return p.read_text()
        if name == "write_file":
            p = repo_path(args["path"])
            if p is None:
                return "DENIED: path is outside the repo."
            if p in PROTECTED:
                return "DENIED: protected file (owned by finance). Put the logic in another file."
            if is_secret(p):
                return "DENIED: secrets file."
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(args["content"])
            return "written"
        if name == "run_tests":
            return run_pytest()[1]
    except Exception as e:
        return f"ERROR: {e}"
    return "unknown tool"

def main(task):
    from dotenv import load_dotenv
    from openai import OpenAI
    load_dotenv(ROOT / ".env")
    client = OpenAI()

    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": task}]
    for step in range(MAX_STEPS):
        resp = client.chat.completions.create(
            model=MODEL, messages=messages, tools=TOOLS)
        msg = resp.choices[0].message
        messages.append(msg)

        if not msg.tool_calls:
            ok, out = run_pytest()
            if ok:
                print("DONE: tests pass")
                return
            messages.append({"role": "user",
                             "content": f"Tests still failing:\n{out}"})
            continue

        for call in msg.tool_calls:
            args = json.loads(call.function.arguments)
            print(f"[tool] {call.function.name} {args.get('path', '')}")
            result = run_tool(call.function.name, args)
            if result.startswith("DENIED"):
                print("   ->", result)
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": result})
    print("STOPPED: step limit reached")

if __name__ == "__main__":
    main(sys.argv[1])
