---
name: cryptanalysis
description: 密码、编码、暗号、隐写一类的题。题面给出密文/一串字符并要求还原明文或回答隐藏信息、古典密码时，先加载本技能；不要靠搜索题面的公司名或密文来碰运气。
---

# Cryptanalysis

## First, get the material right

- Copy the ciphertext exactly: keep case, `+`, `/`, `=`, digits and line breaks.
- Note the title and every explicit hint in the prompt: cipher name, key, alphabet, integer mapping, padding, block size, hash, modulus.
- If the prompt names a cipher (Hill, Vigenère, rail fence, Morse, etc.), load the matching deeper skill before guessing. For `Hill 密码` load `hill-cipher`.

## Working method

1. Run `crypto(text, method="auto")`. Read the `【一层直解】` candidates first, then `【多层组合】`. Pick the candidate that reads like natural language or a flag, not the highest score blindly.
2. Then try specific families with `crypto(text, method=...)`:
   - encodings: `base64`, `base32`, `hex`, `base58`, `base85`, `url`, `html`, `unicode`, `binary`, `octal`, `morse`, `a1z26`, `bacon`, `polybius`
   - classical: `caesar` (optionally `shift`), `rot13`, `rot47`, `atbash`, `affine`, `railfence` (optionally `key` = rails), `vigenere` (optionally `key`), `columnar`, `keyboard`, `hill`, `xor`, `rc4`
3. `method="analyze"` reports length, character classes, letter frequencies and IC. Use it when you need to identify the cipher family.
4. A base64/hex decode that yields high-entropy binary is **not solved**. Note the length and first bytes; look for a key/hint or another layer. Do not keep cycling random `auto` candidates.
5. Verify before answering: the result should be valid readable text (or flag/answer shape), and the question should be answerable from it. Never paste garbage as the answer.
6. If blocked, give the best concrete candidate or say what is missing (e.g. key). Do not invent a successful decryption.
7. When no built-in method fits, load `python-computation` and write a short real program: `run_python` for Python or `run_code` for PowerShell/Java/JavaScript/C# etc. Use it to test candidate keys, count structure, or verify an intermediate result instead of guessing mentally.

## Don't waste rounds searching

Cipher tasks about a made-up company, order, or ledger are self-contained. Web searching the company/name/ciphertext will not reveal the plaintext. Use web search only if the prompt points to a real public document or key source.

## References

- `references/classical-ciphers.md` — quick chooser: what to try for each cipher type, parameters and common traps.
