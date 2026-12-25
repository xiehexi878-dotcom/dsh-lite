# Synthetic classical-cipher dataset

`classical_cipher_synth_v1.jsonl` is generated deterministically by
`python scripts/make_classical_dataset.py` (seed `20261225`).

- 59 prompt-only tasks across 13 families:
  - caesar_unknown 6, caesar_known 4, atbash 4, affine 6, railfence 5,
    vigenere 6, hill_matrix 8, hill_crib 4, layered (Base64+Caesar) 4,
    bacon 3, polybius 3, morse 3, a1z26 3.
- Every `answer` is a unique uppercase English word embedded in the plaintext.
  The prompt asks to return only that word; it never includes the answer or
  the audit fields.
- Fields: `id`, `family`, `prompt`, `answer`, `plaintext`, `ciphertext`,
  `solution` (method/key/shift steps for audit), `format`, `question_kind`.
  **Do not pass fields other than `prompt` to the agent.**
- `python scripts/verify_classical_dataset.py` audits every row by applying
  the recorded solution and comparing against `answer` (59/59 in this run).

List keys:
```
python scripts/eval_classical_dataset.py --baseurl "$env:DSH_BASEURL" --key "$env:DSH_KEY" --limit 5
```
The evaluator passes only `prompt` to `dsh.exe ... prompt <prompt>`, parses
`<hb_result>`, compares the normalized answer and writes `results.jsonl` /
`summary.json` under `eval_runs/`. It needs real model credentials; without
them it stops with a usage error and never invents a score.

Note: some `hill_crib` tasks have a harmless ` Audit code ...` suffix in the
plaintext. That suffix exists only so the 16-byte known-plaintext block is
invertible and does not contain the answer word; it is not leakage.
