---
name: python-computation
description: 需要实际试算、写小程序验证密码算法、穷举候选、解析文本/表格或做复杂计算时加载。心算容易错或规则需要多步推理时，用 run_python 把验证跑出来。
---

# Python computation

Use `run_python(code, timeout?)` when a result needs real computation rather than mental arithmetic.
It runs a self-contained Python snippet in the current workspace and prints stdout/stderr; default limit is 8 seconds (max 20).

## Good uses

- Try several cipher variants or keys and print only those that give readable text.
- Parse a copied table/HTML/JSON and count, sort, compare or sum it.
- Verify arithmetic, date differences, intervals and boundary cases.
- Check a candidate answer against every constraint in the question before submitting.

## How to call it

- Put your whole snippet in `code`; end with `print(...)` for the result you need. The runner has no display and no notebook state between calls.
- Keep output short (a few lines). Avoid printing huge arrays; print the best candidates and counts.
- The project directory is added to `sys.path`; you can `import dsh_crypto as c` to reuse its decoders. Use `crypto` normally for standard methods; use Python for custom combinations/loops.
- Time limit: default 8 s, or pass a larger `timeout` up to 20 when brute force needs it. If it times out, reduce the loop or try a narrower hypothesis.
- Errors and stderr are returned to you. Read the message, fix the code, and retry once rather than guessing.

## Cautions

- Do not use it to open files outside the workspace. For web access, use `web_search` / `web_fetch` instead.
- A program's output is not automatically correct: validate the candidate against the question, and remember the final answer format may need units or plain text only.

See `references/recipes.md` for small patterns (candidate filtering, date/count checks, cipher brute force).
