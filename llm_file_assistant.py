"""LLM file assistant (Part B): lets an OpenAI model call the fs_tools functions.

Usage:
    export OPENAI_API_KEY="sk-..."
    python llm_file_assistant.py            # interactive chat
    python llm_file_assistant.py "Find resumes mentioning Python"
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, Callable, Dict, List, Optional

import fs_tools

MODEL = os.environ.get("LLM_MODEL", "command-a-03-2025")
MAX_ITERATIONS = 10
MAX_TOOL_RESULT_CHARS = 12_000  # keeps huge resumes from blowing up the context

SYSTEM_PROMPT = (
    "You are a resume file assistant. You can list, read, search and write files "
    "inside the user's workspace using the provided tools. Resumes live in the "
    "'resumes' folder; write generated files (e.g. summaries) to the 'summaries' folder. "
    "\n\nRules:\n"
    "1. Always use tools to get real data instead of guessing. Call tools only through "
    "the function-calling interface, never as JSON text in your reply.\n"
    "2. For questions about several files, first call list_files, then call a tool on "
    "EVERY file listed before you answer. Never stop after checking only some of them.\n"
    "3. Never state anything about a file's contents unless you read or searched that "
    "exact file with a tool in this conversation. If you did not check a file, say so "
    "instead of guessing.\n"
    "4. search_in_file is already case-insensitive. Search each file exactly once and "
    "never repeat a search with different casing.\n"
    "5. When writing a summary, call read_file on that file first and include only facts "
    "stated in it. Never add skills, achievements or claims that are not in the text.\n"
    "6. write_file never replaces an existing file by default. If it reports that the file "
    "already exists, tell the user and offer a new filename or ask permission before "
    "retrying with overwrite=true. Never set overwrite=true on your own.\n"
    "7. If a tool returns an error, explain it briefly or try a corrective step.\n"
    "8. Finish with a clear, concise answer that names the files involved."
)

TOOLS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a resume file (PDF, TXT or DOCX) and return its text content and metadata.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {"type": "string", "description": "Path to the file, e.g. 'resumes/john_doe.pdf'."}
                },
                "required": ["filepath"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List files in a directory with name, size and modified date. Optionally filter by extension.",
            "parameters": {
                "type": "object",
                "properties": {
                    "directory": {"type": "string", "description": "Directory path, e.g. 'resumes'."},
                    "extension": {"type": "string", "description": "Optional extension filter such as 'pdf' or '.txt'."},
                },
                "required": ["directory"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write text content to a file, creating folders if needed. Refuses to replace an existing file unless overwrite is true.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {"type": "string", "description": "Destination path, e.g. 'summaries/john_doe_summary.txt'."},
                    "content": {"type": "string", "description": "Text to write."},
                    "overwrite": {"type": "boolean", "description": "Set true ONLY if the user explicitly agreed to replace an existing file. Default false."},
                },
                "required": ["filepath", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_in_file",
            "description": "Case-insensitive keyword search in one file. Returns match count and matches with surrounding text.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {"type": "string", "description": "Path to the file to search."},
                    "keyword": {"type": "string", "description": "Word or phrase to look for."},
                },
                "required": ["filepath", "keyword"],
            },
        },
    },
]

TOOL_FUNCTIONS: Dict[str, Callable[..., Any]] = {
    "read_file": fs_tools.read_file,
    "list_files": fs_tools.list_files,
    "write_file": fs_tools.write_file,
    "search_in_file": fs_tools.search_in_file,
}


def execute_tool(name: str, arguments_json: str) -> str:
    """Run one tool call and return a JSON string (never raises)."""
    func = TOOL_FUNCTIONS.get(name)
    if func is None:
        return json.dumps({"success": False, "error": f"Unknown tool '{name}'."})
    try:
        args = json.loads(arguments_json or "{}")
        if name == "write_file":
            args.setdefault("overwrite", False)  # protect existing files unless told otherwise
        result = func(**args)
    except json.JSONDecodeError as exc:
        result = {"success": False, "error": f"Invalid JSON arguments: {exc}"}
    except TypeError as exc:
        result = {"success": False, "error": f"Bad arguments for {name}: {exc}"}
    except Exception as exc:  # last-resort guard so the loop keeps going
        result = {"success": False, "error": f"Tool crashed: {exc}"}

    text = json.dumps(result, ensure_ascii=False)
    if len(text) > MAX_TOOL_RESULT_CHARS:
        text = json.dumps({
            "truncated": True,
            "note": "Result was too long and was cut off.",
            "partial_result": text[:MAX_TOOL_RESULT_CHARS],
        })
    return text


def run_assistant(
    user_query: str,
    messages: Optional[List[Dict[str, Any]]] = None,
    client: Any = None,
    verbose: bool = True,
) -> str:
    """Send a query to the LLM and run its tool calls until it gives a final answer.

    ``messages`` is the running conversation (mutated in place) so follow-up
    questions keep context.
    """
    if client is None:
        from openai import OpenAI

        client = OpenAI(
            base_url="https://api.cohere.ai/compatibility/v1",
            api_key=os.environ["COHERE_API_KEY"],
        )
    if messages is None:
        messages = []
    if not messages:
        messages.append({"role": "system", "content": SYSTEM_PROMPT})
    messages.append({"role": "user", "content": user_query})

    for _ in range(MAX_ITERATIONS):
        nudges = 0
        try:
            response = client.chat.completions.create(
                model=MODEL, messages=messages, tools=TOOLS, tool_choice="auto"
            )
        except Exception as exc:
            return f"Error calling the OpenAI API: {exc}"

        msg = response.choices[0].message
        assistant_entry: Dict[str, Any] = {"role": "assistant", "content": msg.content or ""}
        if msg.tool_calls:
            assistant_entry["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                }
                for tc in msg.tool_calls
            ]
        messages.append(assistant_entry)

        if not msg.tool_calls: 
            text = (msg.content or "").strip()
            if text.startswith("[{") and '"tool_name"' in text and nudges < 2:
                nudges += 1
                messages.append({
                    "role": "user",
                    "content": "You wrote a tool call as text. Use the function-calling "
                               "feature instead, one tool at a time, and continue the task.",
                })
                continue
            return msg.content or ""

        for tc in msg.tool_calls:
            if verbose:
                print(f"  [tool] {tc.function.name}({tc.function.arguments})")
            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": execute_tool(tc.function.name, tc.function.arguments),
            })

    return "Stopped: reached the maximum number of tool-call rounds without a final answer."


def main() -> None:
    if not os.environ.get("COHERE_API_KEY"):
        sys.exit("Set the COHERE_API_KEY environment variable first.")

    fs_tools.set_base_dir(os.path.dirname(os.path.abspath(__file__)))

    if len(sys.argv) > 1:  # one-shot mode
        print(run_assistant(" ".join(sys.argv[1:])))
        return

    print("Resume file assistant. Type 'exit' to quit.")
    history: List[Dict[str, Any]] = []
    while True:
        try:
            query = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if query.lower() in {"exit", "quit"}:
            break
        if query:
            print(f"\nAssistant: {run_assistant(query, history)}")


if __name__ == "__main__":
    main()
