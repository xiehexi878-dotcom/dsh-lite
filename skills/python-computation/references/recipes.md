# Small recipes for run_python

## Enumerate cipher candidates

```python
import dsh_crypto as c
ct = "..."  # exact ciphertext
for sh in range(26):
    s = c._rot_alpha(ct, -sh)
    if any(w in s.lower() for w in ("the", "flag", "and", "的")):
        print(sh, s)
```

## Check a count from a copied list

```python
items = ["a", "b", "a"]
print(sum(1 for x in items if x == "a"))
```

## Date interval

```python
from datetime import date
print((date(2024, 9, 30) - date(2024, 8, 1)).days + 1)
```

## Validate candidate answers

Print `repr(value)` so whitespace, full-width punctuation and units are visible. Re-read the question's requested format before copying the value into the final answer.
