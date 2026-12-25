#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Audit the synthetic dataset: every record must decrypt to its own answer."""
import json
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import dsh_crypto as dc  # noqa: E402

DATA = os.path.join(ROOT, "datasets", "classical_cipher_synth_v1.jsonl")


def decode(text, step):
    m = step["method"]
    if m == "base64":
        raw = dc._b64raw(text)
        if raw is None:
            raise ValueError("base64 decode failed")
        return raw.decode("utf-8")
    if m == "caesar":
        return dc._rot_alpha(text, -int(step["shift"]))
    if m == "atbash":
        return dc._atbash(text)
    if m == "affine":
        a, b = [int(x) for x in step["key"].split(",")]
        out = dc._affine_dec(text, a, b)
        if out is None:
            raise ValueError("affine invalid")
        return out
    if m == "railfence":
        out = dc._railfence_decrypt(text, int(step["key"]))
        if out is None:
            raise ValueError("railfence invalid")
        return out
    if m == "vigenere":
        out = dc._vigenere_decrypt(text, step["key"])
        if out is None:
            raise ValueError("vigenere invalid")
        return out
    if m == "hill":
        return dc.crypto(text, "hill", key=step["key"], shift=step.get("shift"))
    if m == "bacon":
        return dc._bacon(text)
    if m == "polybius":
        return dc._polybius(text)
    if m == "morse":
        return dc.decode_morse(text)
    if m == "a1z26":
        return dc._a1z26(text)
    raise ValueError("unknown method " + m)


def main():
    rows = [json.loads(x) for x in open(DATA, encoding="utf-8") if x.strip()]
    bad = []
    for r in rows:
        text = r["ciphertext"]
        try:
            for step in r["solution"]:
                out = decode(text, step)
                if out is None:
                    raise ValueError("decoder returned None")
                text = out
            plain = " ".join(text.split())
            answer_ok = r["answer"] in text.upper()
            plain_ok = (" ".join(r["plaintext"].split()) in plain) or plain == r["plaintext"].upper()
            if not (answer_ok and plain_ok):
                bad.append((r["id"], "answer/plain mismatch", text[:200]))
        except Exception as e:
            bad.append((r["id"], type(e).__name__ + ": " + str(e)[:150]))
    counts = Counter(r["family"] for r in rows)
    print("dataset:", DATA)
    print("total:", len(rows), "families:", dict(counts))
    for b in bad[:20]:
        print("BAD:", b)
    print("---- 通过 %d，失败 %d ----" % (len(rows) - len(bad), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
