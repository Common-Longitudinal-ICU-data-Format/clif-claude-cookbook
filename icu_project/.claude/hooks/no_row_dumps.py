#!/usr/bin/env python3
"""PreToolUse hook: keep site data out of the agent's session.

Vendored from Common-Longitudinal-ICU-data-Format/clif-sensitive-data-demo,
.claude/hooks/no-row-dumps.py at commit 9732ded43e80e3b1e442cebd2c024f48a648aafa.
Changes from the source:
  - protected paths are this project's: site_data, config/site.json, .claude/approved-scripts, and
    the data_directory named in config/site.json;
  - the approved-script exemption is removed. In the source it let the agent's own shell run a
    hash-pinned script on real data. Here the agent never runs on site data; a person does, and
    run_at_site.py checks the hash list instead;
  - block messages name this project's commands.

Registered on Read, Grep, Glob, Edit, Write, NotebookEdit and Bash. Exit 2 blocks, and the reason on
stderr is shown to the agent. Path arguments are resolved (symlinks, relative paths, ~, letter case)
before comparison. Extra site folders are read from $CLIF_PHI_PATHS_FILE, ./.clif-phi-paths and
~/.clif/phi-paths. The hook also blocks a Bash command that would print rows: .head( .tail( .sample(
.iloc[ to_string( parquet-tools pqrs. A person working on demo data can export
CLAUDE_ALLOW_ROW_DUMPS=1 to allow those. It fails closed: any error in this script exits 2, and
settings.json adds "onFailure": "block".

It checks the call as written. A script that opens the site path itself is not caught here; the
deny rules, the hash-pinned script list, a person reading the script, and an OS sandbox are the
other layers.
"""
import json, os, pathlib, re, sys

PATH_KEYS = ("file_path", "path", "notebook_path")
TEXT_KEYS = ("command", "pattern")

def block(reason):
    print(reason, file=sys.stderr)
    sys.exit(2)

def resolve(p):
    return os.path.realpath(os.path.expanduser(str(p)))

def is_under(target, root):
    t, r = resolve(target).casefold(), root.casefold()
    return t == r or t.startswith(r + os.sep)

try:
    e = json.load(sys.stdin)
    tool = e.get("tool_name", "")
    inp = e.get("tool_input") or {}
    root = pathlib.Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    cwd = e.get("cwd") or str(root)
    home = os.path.expanduser("~")

    protected = {n: resolve(root / n) for n in ("site_data", "config/site.json", ".claude/approved-scripts")}  # raw -> resolved
    cfg = root / "config" / "site.json"
    if cfg.exists():
        d = (json.load(open(cfg)).get("data_directory") or "").rstrip("/")
        if d:
            protected[d] = resolve(root / d)
    for src in (os.environ.get("CLIF_PHI_PATHS_FILE"), root / ".clif-phi-paths", pathlib.Path(home) / ".clif" / "phi-paths"):
        if src and os.path.isfile(src):
            for line in open(src):
                line = line.strip()
                if line and not line.startswith("#"):
                    protected[line] = resolve(line)

    def spellings(raw, res):  # every way a command might write the location
        out = {raw, res}
        for p in (raw, res):
            if p.startswith(home + "/"):
                out.add("~" + p[len(home):])
        return {s.casefold() for s in out if s}

    hit = None
    for key in PATH_KEYS:
        v = inp.get(key)
        if isinstance(v, str) and v:
            target = v if os.path.isabs(os.path.expanduser(v)) else os.path.join(cwd, v)
            hit = next((raw for raw, res in protected.items() if is_under(target, res)), None)
            if hit:
                break
    if not hit:
        text = " ".join(str(inp.get(k, "")) for k in TEXT_KEYS).casefold()
        hit = next((raw for raw, res in protected.items() if any(s in text for s in spellings(raw, res))), None)

    if hit:
        block(f"Blocked by .claude/hooks/no_row_dumps.py: this {tool} call names site data ({hit}). "
              "Build and test on the demo: uv run run_at_site.py --config config/demo.json. "
              "A person runs the site config in their own terminal and brings back return/.")

    if tool == "Bash" and not os.environ.get("CLAUDE_ALLOW_ROW_DUMPS") and re.search(
            r"\.(head|tail|sample)\s*\(|\.iloc\s*\[|to_string\s*\(|\bparquet-tools\b|\bpqrs\b", str(inp.get("command", ""))):
        block("Blocked by .claude/hooks/no_row_dumps.py: this would print data rows into the transcript. "
              "Use .shape, .dtypes, .columns, counts, or aggregates. For demo data only, a person can "
              "export CLAUDE_ALLOW_ROW_DUMPS=1.")
except SystemExit:
    raise
except Exception as err:
    block(f"no_row_dumps hook failed ({err!r}); blocking to fail closed.")
sys.exit(0)
