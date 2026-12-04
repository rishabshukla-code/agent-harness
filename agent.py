import os
import platform
import anthropic
import datetime
import subprocess
import psutil
import asyncio
import sys
from mcp import Client, StdioServerParameters

client = anthropic.Anthropic()
PROJECT_ROOT = os.path.realpath(os.getcwd())
COMPACT_AT = 20000   # tokens. Tiny on purpose, so you can watch it happen
MCP_SERVERS = {
    "notes": StdioServerParameters(
        command=sys.executable,
        args=[os.path.join(PROJECT_ROOT, "notes_server.py")],
    ),
}

AUTO_APPROVE = False

# Claude Opus 5.5 prices, in dollars per 1 million tokens
PRICE_INPUT = 4.00
PRICE_CACHE_WRITE = 5.00     # about 1.25x normal input
PRICE_CACHE_READ = 0.20      # 20x cheaper than normal input
PRICE_OUTPUT = 20.00

session_cost = 0.0           # running total for the whole chat

def cost_of(usage):
    """Convert one response's token usage into dollars."""
    normal = usage.input_tokens
    cache_write = usage.cache_creation_input_tokens or 0
    cache_read = usage.cache_read_input_tokens or 0
    output = usage.output_tokens

    dollars = (
        normal * PRICE_INPUT
        + cache_write * PRICE_CACHE_WRITE
        + cache_read * PRICE_CACHE_READ
        + output * PRICE_OUTPUT
    ) / 1_000_000
    return dollars

async def _mcp_list_tools(params):
    async with Client(params) as mcp_client:
        result = await mcp_client.list_tools()
        return result.tools

def _unwrap(e):
    """Dig through ExceptionGroups to find the real error inside."""
    while isinstance(e, BaseExceptionGroup) and e.exceptions:
        e = e.exceptions[0]
    return e

def load_mcp_tools():
    claude_tools = []
    routes = {}
    for server_name, params in MCP_SERVERS.items():
        try:
            mcp_tools = asyncio.run(_mcp_list_tools(params))
        except Exception as e:
            print(f"⚠️  Could not connect to MCP server '{server_name}': {_unwrap(e)}")
            continue

        for t in mcp_tools:
            full_name = f"mcp__{server_name}__{t.name}"
            claude_tools.append({
                "name": full_name,
                "description": t.description or "",
                "input_schema": t.input_schema,
            })
            routes[full_name] = (server_name, t.name)
            print(f"🔌 Loaded MCP tool: {full_name}")
    return claude_tools, routes

async def _mcp_call(params, tool_name, args):
    async with Client(params) as mcp_client:
        return await mcp_client.call_tool(tool_name, args)


def call_mcp_tool(full_name, tool_input):
    server_name, tool_name = MCP_ROUTES[full_name]
    try:
        result = asyncio.run(_mcp_call(MCP_SERVERS[server_name], tool_name, tool_input))
    except Exception as e:
        real = _unwrap(e)
        return (
            f"Error: MCP server '{server_name}' failed while running tool '{tool_name}'.\n"
            f"Cause: {type(real).__name__}: {real}\n"
            "The server may have crashed or failed to start. The action may or may not have "
            "happened. If this tool changes data, check the current state before retrying, "
            "and tell the user if it keeps failing."
        ), True

    text = "\n".join(block.text for block in result.content if hasattr(block, "text"))
    return text or "(The tool returned no text.)", bool(result.is_error)

tools = [
    {
        "name": "read_file",
        "description": "Read a text file and return a range of its lines (300 lines by default)."
                       " The first line of the result is a header saying which lines you got"
                       " and how many lines the file has. The header is NOT part of the file."
                       " For large files, use offset and limit to read only the part you need.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to the file, relative to the current folder"},
                "offset": {"type": "integer", "description": "Line number to start from (1 = first line). Default 1."},
                "limit": {"type": "integer", "description": "Maximum number of lines to return. Default 300."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "list_files",
        "description": "Returns the list of files and folders. And folders name end with /"
                        " Use this whenever the user needs a list of files and folders.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Folder to list. Use '.' for the current folder."}
            },
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "Create a new file, or completely overwrite an existing file, with the given content."
                        " Use this for NEW files. To change part of an existing file, use edit_file instead.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path of the file to create or overwrite"},
                "content": {"type": "string", "description": "The full text to write into the file"}
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "edit_file",
        "description": "Edit a file by replacing an exact piece of text with new text."
                        " old_string must match the file exactly (including spaces and indentation)"
                        " and must appear only once. Always read the file first.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to the file to edit"},
                "old_string": {"type": "string", "description": "The exact text to replace"},
                "new_string": {"type": "string", "description": "The text to put in its place"},
            },
            "required": ["path", "old_string", "new_string"],
        },
    },
    {
        "name": "run_command",
        "description": "Run a shell command in the project folder and return its exit code, stdout and stderr."
                       " Commands run in cmd.exe on Windows (use 'dir', not 'ls')."
                       " Use this to run scripts and tests and to check that code works."
                       " Commands time out after 60 seconds.",
        "input_schema": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "The exact command to run, e.g. 'python hello.py'"}
            },
            "required": ["command"],
        },
    },
    {
        "name": "delegate_task",
        "description": "Give a self-contained task to a helper agent that starts with a fresh, empty context."
                    " The helper can read files and list folders, but cannot edit files or run commands."
                    " Only its short final report comes back to you."
                    " Use this for tasks that need a lot of reading (many files, long files),"
                    " so your own context stays small. The helper cannot see this conversation,"
                    " so include everything it needs to know in the task.",
        "input_schema": {
            "type": "object",
            "properties": {
                "task": {"type": "string", "description": "Complete instructions for the helper, including what to report back"}
            },
            "required": ["task"],
        },
    },
    {
        "name": "search_files",
        "description": "Search every text file in a folder (and its subfolders) for lines containing an exact piece of text."
                    " Returns matches as 'path:line_number: line'."
                    " Much cheaper than reading whole files: use this first to find where something is,"
                    " then read only the part you need.",
        "input_schema": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Exact text to look for (case-sensitive)"},
                "path": {"type": "string", "description": "Folder to search. Default '.' (the whole project)."},
            },
            "required": ["pattern"],
        },
    },
]

MCP_TOOLS, MCP_ROUTES = load_mcp_tools()
tools.extend(MCP_TOOLS)

current_folder = os.getcwd()
operating_system = platform.system()
today = datetime.date.today()

if os.path.exists("AGENT.md"):
    with open("AGENT.md", "r", encoding="utf-8") as file:
                    project_memory = file.read()
else:
     project_memory = ""

SYSTEM_PROMPT = f"""You are a helpful coding agent. Use tools to inspect files before answering.

Environment:
- Current folder: {current_folder}
- Operating system: {operating_system}
- Shell: commands run in cmd.exe
- Today's date: {today}

Working style:
- After you write or change code, run it to check that it works.
- If it fails, read the error, fix the code, and run it again.
- If the user denies an action, do not try to work around it. Explain and ask.
- For tasks that need reading many files or long output, use delegate_task so your context stays small.

Project instructions: 
{project_memory}
"""

SUBAGENT_SYSTEM = f"""You are a helper agent working for another AI agent.
Complete the task you are given using your tools. You can only read files; you cannot change files or run commands.
When you are done, reply with a short final report: what you found, with file names and line numbers.
Your final message is the ONLY thing the other agent will see, so make it complete but concise.

Environment:
- Current folder: {current_folder}
- Operating system: {operating_system}
"""

SUBAGENT_TOOLS = [t for t in tools if t["name"] in ("read_file", "list_files","search_files")]

def safe_path(p):
    full = os.path.realpath(os.path.join(PROJECT_ROOT, p))
    try:
        common = os.path.commonpath([full, PROJECT_ROOT])
    except ValueError:
        common = None
    if common != PROJECT_ROOT:
        raise ValueError(f"Access denied: '{p}' is outside the project folder.")
    return full

def ask_permission(description):
    if AUTO_APPROVE:
        print(f"🤖 Auto-approved: {description}")
        return True
    print("\n⚠️  The agent wants to:")
    print(description)
    answer = input("Allow? [y/N] ")
    return answer.strip().lower() == "y"

def kill_process_tree(pid):
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return                                      # already gone
    children = parent.children(recursive=True)     # every descendant
    for child in children:
        try:
            child.kill()
        except psutil.NoSuchProcess:
            pass                                    # it exited on its own
    parent.kill()
    psutil.wait_procs(children + [parent], timeout=5)   # make sure they're dead


def run_subagent(task):
    print(f"\n🤖 Starting helper agent. Task: {task}")
    sub_messages = [{"role": "user", "content": task}]
    _, report = run_agent_turn(
        sub_messages,
        system=SUBAGENT_SYSTEM,
        tool_list=SUBAGENT_TOOLS,
        max_steps=15,
        label="   [helper] ",
    )
    print("🤖 Helper finished.\n")
    return report

def run_tool(name, tool_input):
    try:
        if name == "read_file":
            with open(safe_path(tool_input["path"]), "r", encoding="utf-8") as file:
                lines = file.read().splitlines()

            total = len(lines)
            if total == 0:
                return "[File is empty.]", False

            offset = max(1, int(tool_input.get("offset", 1)))
            limit = max(1, int(tool_input.get("limit", 300)))

            start = offset - 1                      # humans count from 1, Python from 0
            if start >= total:
                return f"Error: offset {offset} is past the end of the file. It has {total} lines.", True
            end = min(start + limit, total)         # never go past the last line

            chunk = lines[start:end]

            header = f"[Lines {offset}-{end} of {total}."
            if end < total:
                header += f" Use offset={end + 1} to read more."
            header += "]"

            return header + "\n" + "\n".join(chunk), False
        elif name == "list_files":
            path = safe_path(tool_input["path"])
            names = []
            for name_in_folder in os.listdir(path):
                full = os.path.join(path, name_in_folder)
                if os.path.isdir(full):
                    name_in_folder = name_in_folder + "/"
                names.append(name_in_folder)
            file_list = "\n".join(names)
            return file_list, False
        elif name == "write_file":
            path = safe_path(tool_input["path"])            # 1. stay inside the project
            content = tool_input["content"]

            if os.path.exists(path):                         # 2. warn if overwriting
                action = f"OVERWRITE existing file {path}"
            else:
                action = f"Create new file {path}"

            if not ask_permission(f"{action}\n--- CONTENT ---\n{content}"):
                return "User denied this action.", True      # 3. human says no

            with open(path, "w", encoding="utf-8") as file:  # 4. write it
                file.write(content)
            return f"Wrote {len(content)} characters to {path}.", False
        elif name == "edit_file":
            path = safe_path(tool_input["path"])
            old = tool_input["old_string"]
            new = tool_input["new_string"]

            with open(path, "r", encoding="utf-8") as file:
                  text = file.read()
            count = text.count(old)
            if count == 0:
                 return "Error: old_string not found in the file. Read the file again and copy the text exactly.", True
            if count > 1:
                 return f"Error: old_string matches {count} places. Include more surrounding text to make it unique.", True
            if not ask_permission(f"Edit {path}\n--- OLD ---\n{old}\n--- NEW ---\n{new}"):
                 return "User denied this action.", True

            new_text = text.replace(old, new, 1)
            with open(path, "w", encoding="utf-8") as file:
                 file.write(new_text)
            return f"Edited {path} successfully.", False
        elif name == "run_command":
            command = tool_input["command"]

            # 1. Always ask: commands can do anything your account can do
            if not ask_permission(f"Run command:\n  {command}"):
                return "User denied this action.", True

            # 2. Run it inside the project folder, with a time limit
            proc = subprocess.Popen(
                command,
                shell=True,
                cwd=PROJECT_ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                stdout, stderr = proc.communicate(timeout=60)   # wait up to 60s
            except subprocess.TimeoutExpired:
                kill_process_tree(proc.pid)                     # kill cmd.exe AND its children
                stdout, stderr = proc.communicate()             # collect what was printed
                return (
                    "Error: command timed out after 60 seconds and was killed.\n"
                    f"--- STDOUT ---\n{stdout}\n--- STDERR ---\n{stderr}"
                ), True

            # 3. Build one readable string for Claude
            output = (
                f"Exit code: {proc.returncode}\n"
                f"--- STDOUT ---\n{stdout}\n"
                f"--- STDERR ---\n{stderr}"
            )

            # 4. Keep only the last 10,000 characters
            if len(output) > 10000:
                output = "...(output truncated)...\n" + output[-10000:]

            # 5. Non-zero exit code = the command failed
            return output, proc.returncode != 0
        elif name == "delegate_task":
            report = run_subagent(tool_input["task"])
            return report, False
        elif name == "search_files":
            pattern = tool_input["pattern"]
            folder = safe_path(tool_input.get("path", "."))
            matches = []

            for root, dirs, files in os.walk(folder):
                dirs[:] = [d for d in dirs if d not in (".venv", "__pycache__", ".git")]
                for fname in files:
                    fpath = os.path.join(root, fname)
                    try:
                        with open(fpath, "r", encoding="utf-8") as f:
                            for num, line in enumerate(f, start=1):
                                if pattern in line:
                                    rel = os.path.relpath(fpath, PROJECT_ROOT)
                                    matches.append(f"{rel}:{num}: {line.rstrip()}")
                    except (UnicodeDecodeError, PermissionError):
                        continue

            if not matches:
                return f"No lines contain '{pattern}'.", False
            if len(matches) > 100:
                extra = len(matches) - 100
                return "\n".join(matches[:100]) + f"\n...and {extra} more. Use a more specific pattern.", False
            return "\n".join(matches), False
        elif name in MCP_ROUTES:
            if not ask_permission(f"Call MCP tool {name} with:\n  {tool_input}"):
                return "User denied this action.", True
            return call_mcp_tool(name, tool_input)
        else:
            return f"Unknown tool: {name}", True
    except Exception as e:
        return f"Error: {e}", True


SUMMARY_REQUEST = """Summarize our conversation so far. We will continue it using ONLY your summary.
Include:
- What the user wants, and their preferences
- Every file created or changed, and what it contains now
- Commands that were run and their important results
- Anything the user denied or told you not to do
- Tasks that are not finished
Be concise. Leave out details that can be re-read from files."""

def compact(messages):
    global session_cost
    response = client.messages.create(
        model="claude-opus-5-5",
        max_tokens=4000,
        cache_control={"type": "ephemeral"},
        system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
        tools=tools,
        tool_choice={"type": "none"},
        messages=messages + [{"role": "user", "content": SUMMARY_REQUEST}],
    )
    session_cost += cost_of(response.usage)

    summary = "".join(b.text for b in response.content if b.type == "text")

    messages[:] = [
        {"role": "user", "content": f"[Summary of our earlier conversation]\n{summary}"},
        {"role": "assistant", "content": "Got it. I'll continue from this summary."},
    ]
    return summary

def run_agent_turn(messages, system=SYSTEM_PROMPT, tool_list=tools, max_steps=10, label=""):
    global session_cost
    turn_cost = 0.0
    context_size = 0
    final_text = "(The agent stopped before finishing.)"

    for step in range(max_steps):
        response = client.messages.create(
            model="claude-opus-5-5",
            max_tokens=16000,
            cache_control={"type": "ephemeral"},
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            tools=tool_list,
            messages=messages,
        )
        turn_cost += cost_of(response.usage)
        u = response.usage
        print(
            f"{label}Tokens → uncached: {u.input_tokens} | "
            f"cache write: {u.cache_creation_input_tokens or 0} | "
            f"cache read: {u.cache_read_input_tokens or 0} | "
            f"out: {u.output_tokens}"
        )
        context_size = u.input_tokens + (u.cache_creation_input_tokens or 0) + (u.cache_read_input_tokens or 0)
        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason != "tool_use":
            for block in response.content:
                if block.type == "text":
                    print(f"{label}{block.text}")

            if response.stop_reason == "end_turn":                    # ← the "Claude is done" check
                final_text = "".join(b.text for b in response.content if b.type == "text")   # ← 2. NEW: just before break
                break
            
            if response.stop_reason == "max_tokens":
                print(f"{label}⚠️ Warning: answer was cut off (hit max_tokens).")

                unanswered = [block for block in response.content if block.type == "tool_use"]
                if unanswered:
                    error_results = []
                    for block in unanswered:
                        error_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": "Your response was cut off (max_tokens) before this tool "
                                        "call finished, so it did NOT run. If you were writing a "
                                        "large file, write it in smaller parts.",
                            "is_error": True,
                        })
                    messages.append({"role": "user", "content": error_results})
                    print(f"{label}   Answered {len(error_results)} cut-off tool call(s) with an error.")
            break                       # Claude is done

        tool_results = []               # ONE list for ALL tool calls in this response
        for block in response.content:
            if block.type == "tool_use":
                print(f"{label}{block.name}({block.input})")
                result, is_error = run_tool(block.name, block.input)
                tool_results.append({
                        "type": "tool_result", "tool_use_id": block.id, "content": result, "is_error": is_error,}
                )
        messages.append({"role": "user", "content": tool_results})

    
    else:
        print(f"{label}Stopped: hit {max_steps} steps")

    session_cost += turn_cost
    print(f"{label}💰 This turn: ${turn_cost:.4f} | Session: ${session_cost:.4f}")
    return context_size, final_text

def main():
    last_size = 0
    messages = []

    while True:
        question = input("You: ")
        if question.strip().lower() == "exit":
            break
        if not question.strip():
            continue

        if last_size > COMPACT_AT:
            print(f"🗜️ Context is {last_size} tokens, compacting...")
            summary = compact(messages)
            print("----- SUMMARY -----")
            print(summary)
            print("-------------------")

        messages.append({"role": "user", "content": question})
        last_size, _ = run_agent_turn(messages)

if __name__ == "__main__":
    main()