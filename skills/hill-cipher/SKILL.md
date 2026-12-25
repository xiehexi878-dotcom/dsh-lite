---
name: hill-cipher
description: 题面明确写 Hill 密码、需要 Hill 矩阵加解密，或密文是 UTF-8 字节经 4 字节块线性变换得到的无密钥题时加载。加载后先看有没有给矩阵/known plaintext，再试 hill 工具。
---

# Hill cipher

Read the prompt's encoding note first. Byte-oriented Hill uses `mod 256`; it is **not** the usual mod-26 letter Hill cipher.

## When the key is given

A Hill key is usually written row by row. Pass it to the tool as a flat matrix:

```text
crypto(text=<ciphertext>, method="hill", key="a,b,c,d;e,f,g,h;i,j,k,l;m,n,o,p")
```

For a 2×2 key `[[3,3],[2,5]]`, `key="3,3;2,5"` works. If the ciphertext is base64, pass it unchanged; the tool decodes it. If the prompt gives an integer list instead, pass the bytes via a base64/hex string when possible.

## When no key is given

This is a cryptanalysis task. Work in this order:

1. Decode the base64 ciphertext to raw bytes. Note length `L`.
2. Guess block size `n`: Hill transforms blocks of `n` bytes. Try divisors of `L`. Repeated blocks are informative: if all `2`-byte repeats are contained in repeated `4`-byte blocks and many 4-byte blocks repeat, `n=4` is likely. Our observed tasks had 1808 bytes = 452×4 and `n=4`.
3. Think of the model as `p_i = A·c_i (mod 256)` where `A = K⁻¹`; the matrix must be invertible: **det(A) is odd**.
4. Try a **known-plaintext crib** only when you have a phrase that is very likely to occur verbatim in the plaintext. Pass it as the key text, e.g. `key="白杨站转来的行李包裹"`. The tool checks every offset and block size 2,3,4,5,6,8; it needs at least `n²` known bytes (16 bytes for n=4) to recover a 4×4 matrix. When the block statistics clearly support n=4, pass `shift=4` to limit the search to that block size. The phrase should be exact; do not use only a company name if it is too short.
5. If the crib tool returns nothing, don't repeat more near-synonym phrases blindly (the traces show this wastes rounds). You need either a different exact crib, the key, or a real cryptanalysis solver. A fabricated guess is not a decryption.

## Never call this a solved decryption unless

- the recovery matrix is invertible (det odd);
- applying it to **all** blocks yields valid UTF-8 (preferably natural Chinese text); and
- the text answers the question. A short window can look like Chinese under a singular matrix by chance — reject that false positive.

See `references/hill-notes.md` for the matrix formulas, bounds and known traps from real attempts.
