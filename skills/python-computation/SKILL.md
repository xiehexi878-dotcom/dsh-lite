---
name: python-computation
description: 需要实际试算、写小程序验证密码算法、穷举候选、解析文本/表格或做复杂计算时加载。可用 Python、PowerShell、Java、JavaScript、C# 等多种语言，由 run_python / run_code 跑出结果。
---

# Python computation

Use `run_python(code, timeout?)` for Python when a result needs real computation rather than mental arithmetic.
It runs a self-contained Python snippet in the current workspace and prints stdout/stderr; default limit is 8 seconds (max 60).
For other languages use `run_code(code, language, timeout?)`: PowerShell, Java, JavaScript, C#, and also
Ruby/Perl/PHP/Go/Rust/batch if they are installed. Ask for an unsupported language and the tool replies with the available list.

## Good uses

- Try several cipher variants or keys and print only those that give readable text.
- Parse a copied table/HTML/JSON and count, sort, compare or sum it.
- Verify arithmetic, date differences, intervals and boundary cases.
- Check a candidate answer against every constraint in the question before submitting.

## How to call it

- **Generic loop for an unfamiliar problem**: use `write_file` to save `solver.py` in the workspace, run it with `run_python` (or `run_code` in another language), inspect the output, patch the file and rerun. `read_file` is for reading back your script/data. This is the preferred fallback when no built-in method fits — do not wait for a bespoke tool for every cipher.
- Put your whole snippet in `code`; end with `print(...)` (or `Write-Output` / `System.out.println` / `WScript.Echo` / `Console.WriteLine`) for the result you need. The runner has no display and no notebook state between calls.
- Keep output short (a few lines). Avoid printing huge arrays; print the best candidates and counts.
- The project directory is added to `sys.path`; you can `import dsh_crypto as c` to reuse its decoders. Use `crypto` normally for standard methods; use Python for custom combinations/loops.
- Time limit: default 8 s, or pass a larger `timeout` up to 60 when brute force or a solver needs it. If it times out, reduce the loop or try a narrower hypothesis. Output is unbuffered, so progress printed before a timeout is returned.
- A different language can be faster or more natural for the same brute force (e.g. Java loops, PowerShell for Windows data, JavaScript for a quick numeric check). Do not waste time if a language is not installed; `run_code` tells you what is available.
- Errors and stderr are returned to you. Read the message, fix the code, and retry once rather than guessing.

## Cautions

- Do not use it to open files outside the workspace. For web access, use `web_search` / `web_fetch` instead.
- A program's output is not automatically correct: validate the candidate against the question, and remember the final answer format may need units or plain text only.

See `references/recipes.md` for small Python patterns and `references/languages.md` for multi-language entry examples.
