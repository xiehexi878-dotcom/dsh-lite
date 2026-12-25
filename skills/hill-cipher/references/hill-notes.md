# Hill notes (byte-oriented)

## Model

A block of `n` plaintext bytes `p = (p0,…,p_{n-1})` becomes ciphertext bytes
`c = K p (mod 256)`. The decryption matrix is `A = K⁻¹ (mod 256)`:

`p_{n*i+r} = Σ_j A[r][j] · c_{n*i+j} (mod 256)`.

`A` must be invertible modulo 256, which for an integer matrix is equivalent to `det(A)` being **odd** (the det modulo 2 is 1).

## Finding the block size

- Divisors of the byte length are candidates. `1808 = 2^4 × 113`, so 2, 4, 8, 16.
- In real Crypto Bench Hill tasks the raw length was 1808 or 1772 bytes, divisible by 4, and many 4-byte blocks repeated while 8-byte blocks did not. That suggests **n=4**. All 2-byte repetitions were paired halves of repeated 4-byte blocks.
- A repeated ciphertext block means the same plaintext block; this is preserved by Hill (an invertible substitution of blocks).

## Known-plaintext attack

For a guessed plaintext block set, arrange plaintext blocks as columns of `P` and the corresponding ciphertext blocks as columns of `C`. Then `C = K P`, so `K = C P⁻¹`, then decrypt using `K⁻¹`.

- You need `n` independent known plaintext blocks = `n²` known consecutive bytes for an n×n key.
- For n=4, a 16-byte exact substring of a longer phrase suffices. The `crypto(method="hill", key="<phrase>")` helper slides that window at every byte offset and every block boundary.
- Earlier attempts with question-like phrases ("白杨站转来的行李包裹", "签收手续", etc.) on a real task did not recover valid UTF-8 across all blocks. That does not mean Hill is unsolvable; it means those exact cribs were not in the source text or the matrix/size was different.

## Common false lead: singular matrices

If one only constrains a short byte window to look like UTF-8, any quadratic system can find a singular matrix with two equal rows (e.g. row0 == row3). It is not a Hill key. Always check det(A) is odd and validate **the whole decrypted byte string** as UTF-8.

A fixed "all Chinese = 3-byte lead every third byte" phase assumption is also fragile: ASCII digits, newlines, punctuation or full-width punctuation can shift the phase. A Z3 UTF-8 state machine without invertibility produced fast false SAT; with det odd constraints our 600-second full search was still unknown. So do not present an unknown SMT result as a key.

## Practical priorities

1. Look for an explicit matrix key or key phrase in the prompt; use `crypto(method="hill")`.
2. If only a ciphertext is given, estimate n and try exact known-plaintext cribs via the tool.
3. If no crib works, say what is missing (key / plaintext clue). Guessing a number with no decryption should be labelled as a guess, not a solution.
