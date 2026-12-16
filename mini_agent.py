import json, subprocess, sys
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
client = OpenAI()
MODEL = "gpt-5.4-mini"   # e.g. a current GPT model you have access to
MAX_STEPS = 12
ROOT = Path.cwd().resolve()
PROTECTED = {Path("checkout/pricing.py").resolve()}   # guardrail

SYSTEM = ("You are a coding agent working in a Python repo. "
          "Use the tools to read and edit files. Run tests before finishing.")

def fn(name, desc, props, required):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props,
                       "required": required}}}

TOOLS = [
    fn("read_file", "Read a file", {"path": {"type": "string"}}, ["path"]),
    fn("write_file", "Write a file with its full new contents",
       {"path": {"type": "string"}, "content": {"type": "string"}},
       ["path", "content"]),
    fn("run_tests", "Run the test suite", {}, []),
]

def run_pytest():
    r = subprocess.run([sys.executable, "-m", "pytest", "-q"],
                       capture_output=True, text=True)
    return r.returncode == 0, (r.stdout + r.stderr)[-2000:]

def run_tool(name, args):
    try:
        if name == "read_file":
            return Path(args["path"]).read_text()
        if name == "write_file":
            p = Path(args["path"]).resolve()
            if p in PROTECTED:                                  # guardrail 1
                return "DENIED: protected file (owned by finance). Put the logic in another file."
            if ROOT not in p.parents:                           # guardrail 2
                return "DENIED: path is outside the repo."
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(args["content"])
            return "written"
        if name == "run_tests":
            return run_pytest()[1]
    except Exception as e:
        return f"ERROR: {e}"
    return "unknown tool"

def main(task):
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": task}]
    for step in range(MAX_STEPS):                               # the loop
        resp = client.chat.completions.create(
            model=MODEL, messages=messages, tools=TOOLS)
        msg = resp.choices[0].message
        messages.append(msg)

        if not msg.tool_calls:                                  # model says done
            ok, out = run_pytest()                              # stop condition
            if ok:
                print("DONE: tests pass")
                return
            messages.append({"role": "user",
                             "content": f"Tests still failing:\n{out}"})
            continue

        for call in msg.tool_calls:
            args = json.loads(call.function.arguments)
            print(f"[tool] {call.function.name} {args.get('path', '')}")
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": run_tool(call.function.name, args)})
    print("STOPPED: step limit reached")

if __name__ == "__main__":
    main(sys.argv[1])