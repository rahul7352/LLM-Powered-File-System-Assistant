# LLM-Powered File System Assistant

Type plain English ("Find resumes mentioning Python experience") and an LLM
(Cohere, through its OpenAI-compatible API) calls local file tools to answer.
The model never touches the disk: it only chooses a tool and its arguments.
This program runs the function and sends the result back to the model.

## How it works

1. The tools are described to the LLM as JSON schemas (name, purpose, inputs).
2. The user's request and the schemas are sent to the model.
3. If the model asks for a tool, the program runs it and returns the result.
4. Steps 2-3 repeat (max 10 rounds) until the model gives a final text answer.

## Project layout

| File | Purpose |
|---|---|
| `fs_tools.py` | Part A: `read_file`, `list_files`, `write_file`, `search_in_file` |
| `llm_file_assistant.py` | Part B: tool schemas, dispatcher, tool-calling loop, CLI |
| `generate_samples.py` | Creates sample PDF/DOCX/TXT resumes in `resumes/` |
| `tests/` | pytest suite: 35 tests for the tools and the LLM loop |
| `pytest.ini` | Puts the project root on the import path for tests |
| `requirements.txt` | Python dependencies |

## Setup

```bash
python -m venv venv
venv\Scripts\activate            # Mac/Linux: source venv/bin/activate
pip install -r requirements.txt
python generate_samples.py       # creates 5 sample resumes in resumes/
```

Set your Cohere API key (create one at https://dashboard.cohere.com):

```powershell
$env:COHERE_API_KEY="your-key"           # PowerShell
```
```bash
export COHERE_API_KEY="your-key"         # Mac/Linux
```

Optional: choose a different model (default is `command-a-plus-05-2026`):

```powershell
$env:LLM_MODEL="command-a-03-2025"
```

The key is read from the environment and is never stored in code.

## Run

```bash
python llm_file_assistant.py                                  # interactive chat
python llm_file_assistant.py "Find resumes mentioning Python experience"   # one-shot
pytest                                                        # run the tests (no API key needed)
```

## Tool reference

| Tool | Returns |
|---|---|
| `read_file(filepath)` | `{success, filepath, filename, content, metadata{file_type, size_bytes, modified, char_count, word_count, page_count}, warnings}` |
| `list_files(directory, extension=None)` | List of `{name, path, size_bytes, modified}`. Extension accepts `pdf` or `.pdf`. |
| `write_file(filepath, content, overwrite=True)` | `{success, filepath, bytes_written, overwritten}`. Creates parent folders. With `overwrite=False`, an existing file is left untouched and the tool returns an error with `already_exists: true`. |
| `search_in_file(filepath, keyword)` | `{success, match_count, matches[{line, position, context}]}`. Case-insensitive, about 100 characters of context on each side. |

Every tool returns `{"success": False, "error": "..."}` on failure instead of raising.

## Example session (real run)

```
You: Read all resumes in the resumes folder
  [tool] list_files({"directory":"resumes"})
  [tool] read_file({"filepath":"resumes/alex_lee.txt"})
  [tool] read_file({"filepath":"resumes/jane_smith.docx"})
  [tool] read_file({"filepath":"resumes/john_doe.pdf"})
  [tool] read_file({"filepath":"resumes/priya_nair.pdf"})
  [tool] read_file({"filepath":"resumes/sam_wilson.txt"})

Assistant: Here are the contents of the resumes in the resumes folder:

**alex_lee.txt**
Alex Lee
ML Engineer, 3 years of experience
Skills: python, PyTorch, scikit-learn, Docker
Deployed recommendation models serving 50k users.

**jane_smith.docx**
Jane Smith
Backend Developer, 7 years of experience
Skills: Java, Spring Boot, Kafka, PostgreSQL
Led a team of 4 building payment microservices.

**john_doe.pdf**
John Doe
Data Engineer, 5 years of experience
Skills: Python, SQL, Airflow, AWS
Built ETL pipelines in Python processing 2M rows daily.

**priya_nair.pdf**
Priya Nair
Frontend Developer, 4 years of experience
Skills: JavaScript, React, TypeScript, CSS
Rebuilt a dashboard that cut load time by 40 percent.

**sam_wilson.txt**
Sam Wilson
DevOps Engineer, 6 years of experience
Skills: Kubernetes, Terraform, Bash, Azure
Automated deployments for 30 services.

You: Find resumes mentioning Python experience
  [tool] list_files({"directory":"resumes"})
  [tool] search_in_file({"filepath":"resumes/alex_lee.txt","keyword":"Python"})
  [tool] search_in_file({"filepath":"resumes/jane_smith.docx","keyword":"Python"})
  [tool] search_in_file({"filepath":"resumes/john_doe.pdf","keyword":"Python"})
  [tool] search_in_file({"filepath":"resumes/priya_nair.pdf","keyword":"Python"})
  [tool] search_in_file({"filepath":"resumes/sam_wilson.txt","keyword":"Python"})

Assistant: I found Python experience in the following resumes:
- alex_lee.txt
- john_doe.pdf

You: Create a summary file for john_doe.pdf
  [tool] read_file({"filepath":"resumes/john_doe.pdf"})
  [tool] write_file({"filepath":"summaries/john_doe_summary.txt","content":"John Doe\nData Engineer, 5 years of experience\nSkills: Python, SQL, Airflow, AWS\nBuilt ETL pipelines in Python processing 2M rows daily."})

Assistant: I have created a summary file for john_doe.pdf at summaries/john_doe_summary.txt.
```

What this run demonstrates:
- The model chains tools by itself: it lists the folder first, then reads or searches each file.
- Search is case-insensitive: Alex's resume says "python" in lowercase and was still matched.
- The summary was written only after reading the source file, and it contains only facts from the resume.

Overwrite protection was added after this recording and is covered by unit tests
(`test_write_overwrite_false_protects_existing_file`, `test_llm_write_does_not_overwrite_by_default`).
To see it live, ask for the same summary twice: the second `write_file` call is refused and the model reports that the file already exists.

## Design decisions

- **Tools never raise.** Failures come back as `{"success": False, "error": ...}` so the LLM can read the error and recover.
- **Tools are independent of the LLM.** `fs_tools.py` knows nothing about any provider, so changing providers touches only `llm_file_assistant.py`.
- **Provider swap via the OpenAI-compatible endpoint.** The code uses the `openai` SDK with `base_url="https://api.cohere.ai/compatibility/v1"`, so the same tool schemas and loop work for Cohere, OpenAI or OpenRouter.
- **Overwrite protection.** `write_file` has an `overwrite` flag (default `True`, a plain write). When the LLM calls the tool, the assistant forces `overwrite=False` unless the model passes it explicitly, and the system prompt tells the model to ask the user before ever replacing a file. The model gets a clear error (`already_exists`) and can suggest a new filename.
- **Path sandbox.** All paths are resolved inside a base directory and `../` escapes are rejected. The base can be changed with `set_base_dir()` or the `FS_TOOLS_BASE_DIR` environment variable.
- **Error coverage.** Missing file, directory instead of file, unsupported type, corrupt or encrypted PDF/DOCX, empty or scanned file (warning), and bad encoding (UTF-8 with Latin-1 fallback).
- **Loop safety.** Max 10 tool rounds, tool output truncated to 12,000 characters (returned as valid JSON with a `truncated` flag), malformed arguments and unknown tools return errors instead of crashing, and API errors are reported to the user.
- **Prompt rules for reliability.** The system prompt requires the model to check every file before answering a multi-file question, to claim nothing about files it didn't open, and to read a file before summarizing it.
- **Testable without network.** The loop accepts an injected client, so tests use a fake client and need no API key.

## Limitations

- LLM behavior varies by model and by run. During development, a weaker model sometimes stopped after checking only some files or described files it hadn't read. The numbered prompt rules fixed this in the final run, but a different model may still skip steps. Verify answers against the files.
- Scanned (image-only) PDFs have no text layer and OCR is not included. These return a warning.
- Free Cohere trial keys are rate-limited, so long multi-step requests may need a retry.
- Compiled dependencies (`jiter`, `lxml`) can be blocked by strict Windows Application Control policies on managed machines. If you see a "DLL load failed" error, rerun after the first scan completes or ask IT to allowlist the file.

## Possible improvements

- OCR for scanned PDFs.
- A confirmation prompt in the CLI before an approved overwrite.
- A `search_in_directory` tool so one call checks all files.
- Streaming responses and a simple web UI.