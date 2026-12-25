# Classical ciphers: what to try

| What the ciphertext looks like | Try first | Tool arguments |
|---|---|---|
| Only A–Z/a–z, spaces preserved | Caesar, ROT13, Atbash, Vigenère, rail fence | `method="auto"`; then `caesar`, `atbash`, `vigenere`, `railfence` |
| A–Z/a–z with no spaces | Caesar / affine / rail fence / Vigenère | `auto` tries Caesar and rail fence; use `analyze` for IC |
| `=` or `+` `/` and mixed case | base64 / base64url | `method="base64"` |
| only 0-9a-f (even length) | hex bytes → text | `method="hex"` |
| 0/1 groups | binary ASCII | `method="binary"` |
| dots and dashes | Morse | `method="morse"` |
| A/B letters in groups of five | Bacon | `method="bacon"` |
| digits 1–26 | A1Z26 | `method="a1z26"` |
| digit pairs 11–55 | Polybius square | `method="polybius"` |
| text from a keyboard one key off | QWERTY shift | `method="keyboard"` |
| bytes XORed with one byte/key | XOR | `method="xor"` (`key` optional) |
| prompt explicitly says Hill 密码 | Hill — load `hill-cipher` skill | `method="hill"` |

## Parameter notes

- **Caesar**: `shift=3` decrypts a ciphertext made by shifting forward 3. If no shift is given, `crypto` ranks all 25 shifts.
- **Vigenère**: give the key if the prompt gives one. Without a key, `crypto` tries a column-frequency attack for English text (not reliable for very short texts).
- **Rail fence**: `key` is the number of rails. Without a key, 2–10 rails are ranked.
- **Affine**: no key gives a ranked list of (a,b) candidates.
- **Hill**: `key` may be a numeric row-major matrix (`"3,3;2,5"`) or, as a known-plaintext attack, a phrase that really appears in the plaintext. It needs `det(K)` odd (matrices mod 256). See the `hill-cipher` skill.
- **XOR**: text may be hex or base64 ciphertext; `key` may be text or hex. `auto` does single-byte XOR brute force and reports the best readable candidates.

## Traps

- `auto` scores candidates by rough text-likeness; always read them and verify the whole string.
- A singular Hill-looking matrix can map a short window to plausible Chinese by chance — require invertibility and whole-text validity.
- Unicode input to Caesar/affine leaves non-ASCII characters unchanged; that is normal.
- If an encoding is nested (base64 → hex → text), `auto` depth 4 usually finds it. Read the path label (e.g. `base64 -> hex`).
