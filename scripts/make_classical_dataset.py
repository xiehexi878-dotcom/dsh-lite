#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate a deterministic synthetic classical-cipher dataset.

The JSONL is prompt-only for the agent: `prompt` contains ciphertext + question,
`answer` is the only expected final answer. `plaintext` and `solution` are for
dataset auditing/verification, not part of the prompt handed to the agent.

Run: python scripts/make_classical_dataset.py
"""
import base64
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import dsh_crypto as dc  # noqa: E402

SEED = 20261225
OUT = os.path.join(ROOT, "datasets", "classical_cipher_synth_v1.jsonl")
MANIFEST = os.path.join(ROOT, "datasets", "classical_cipher_synth_v1.manifest.json")

WORDS = [
    "AMBER", "BRIDGE", "CACTUS", "DELTA", "EMBER", "FJORD", "GARNET", "HARBOR", "IVORY", "KESTREL",
    "LANTERN", "MARBLE", "NEEDLE", "ORCHID", "PEBBLE", "QUARTZ", "RIDDLE", "SILVER", "TUNDRA", "UMBRA",
    "VELVET", "WILLOW", "XENON", "YARROW", "ZIRCON", "ANCHOR", "BEACON", "CEDAR", "DRIFT", "FALCON",
    "GLACIER", "HAZEL", "INDIGO", "KERNEL", "LAGOON", "MAGNET", "NOBLE", "OLIVE", "PRISM", "QUILT",
    "RAVEN", "SPARROW", "THISTLE", "USHER", "VIOLET", "WALNUT", "ZENITH", "ALMOND", "BAMBOO", "CANYON",
    "DUSK", "EAGLE", "FLAME", "GROVE", "HONEY", "ISLAND", "KETTLE", "LEMON", "MEADOW", "NORTH",
]

COUNTS = [
    ("caesar_unknown", 6),
    ("caesar_known", 4),
    ("atbash", 4),
    ("affine", 6),
    ("railfence", 5),
    ("vigenere", 6),
    ("hill_matrix", 8),
    ("hill_crib", 4),
    ("layered", 4),
    ("bacon", 3),
    ("polybius", 3),
    ("morse", 3),
    ("a1z26", 3),
]

PLAIN_TEMPLATES = [
    "FIELD NOTE {n}: the verification word is {w}. The sealed parcel stayed in the north annex.",
    "STATION LOG {n}: the verification word {w} was written beside the depot stamp.",
    "ARCHIVE {n}: the inspector marked the verification word {w} on the back of the ledger.",
    "DELIVERY REPORT {n}: the verification word {w} appears above the clerk's signature.",
]

QUESTION = "问题：还原明文后，材料中的核验口令是什么？只返回大写英文口令。"


def affine_enc(text, a, b):
    out = []
    for ch in text:
        if "a" <= ch <= "z":
            out.append(chr(97 + (a * (ord(ch) - 97) + b) % 26))
        elif "A" <= ch <= "Z":
            out.append(chr(65 + (a * (ord(ch) - 65) + b) % 26))
        else:
            out.append(ch)
    return "".join(out)


def vigenere_enc(text, key):
    k = [ord(c) - 97 for c in key.lower() if "a" <= c <= "z"]
    out = []
    j = 0
    for ch in text:
        if ch.isascii() and ch.isalpha():
            out.append(dc._rot_alpha(ch, k[j % len(k)]))
            j += 1
        else:
            out.append(ch)
    return "".join(out)


def rail_encrypt(text, rails):
    pattern = []
    r, d = 0, 1
    for _ in range(len(text)):
        pattern.append(r)
        if r == rails - 1:
            d = -1
        elif r == 0:
            d = 1
        r += d
    rows = [[] for _ in range(rails)]
    for i, ch in enumerate(text):
        rows[pattern[i]].append(ch)
    return "".join("".join(row) for row in rows)


def hill_encrypt(text, A):
    n = len(A)
    raw = text.encode("utf-8")
    raw += b" " * ((-len(raw)) % n)
    out = bytearray()
    for i in range(0, len(raw), n):
        for r in range(n):
            out.append(sum(A[r][j] * raw[i + j] for j in range(n)) % 256)
    return base64.b64encode(bytes(out)).decode("ascii")


def random_hill_key(rng):
    for _ in range(1000):
        A = [[rng.randrange(256) for _ in range(4)] for _ in range(4)]
        if dc._matrix_inv256(A) is not None:
            return A
    raise RuntimeError("could not generate invertible Hill matrix")


def key_str(A):
    return ";".join(",".join(map(str, row)) for row in A)


def bacon_enc(word):
    return " ".join("".join("B" if (v >> (4 - j)) & 1 else "A" for j in range(5))
                    for v in (ord(c) - 65 for c in word))


def polybius_enc(word):
    square = "ABCDEFGHIKLMNOPQRSTUVWXYZ"
    out = []
    for c in word:
        i = square.index(c)
        out.append("%d%d" % (i // 5 + 1, i % 5 + 1))
    return " ".join(out)


def a1z26_enc(word):
    return " ".join(str(ord(c) - 64) for c in word)


MORSE = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....",
    "I": "..", "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---", "P": ".--.",
    "Q": "--.-", "R": ".-.", "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-",
    "Y": "-.--", "Z": "--..",
}


def morse_enc(word):
    return " ".join(MORSE[c] for c in word)


def main():
    rng = random.Random(SEED)
    words = list(WORDS)
    rng.shuffle(words)
    if sum(n for _, n in COUNTS) > len(words):
        raise RuntimeError("not enough unique answer words")
    out = []
    wi = 0
    qi = 0
    for kind, count in COUNTS:
        for k in range(count):
            wi += 1
            qi += 1
            word = words[wi - 1]
            plain = PLAIN_TEMPLATES[(qi - 1) % len(PLAIN_TEMPLATES)].format(n=qi, w=word)
            rec = {"id": "synth-%03d-%s" % (qi, kind), "family": kind, "answer": word,
                   "question_kind": "cipher-text verification word"}
            if kind in ("caesar_unknown", "caesar_known"):
                shift = rng.randrange(1, 26)
                ct = dc._rot_alpha(plain, shift)
                how = "位移量未知" if kind == "caesar_unknown" else "加密时每个字母向前移动了 %d 位（shift=%d）" % (shift, shift)
                prompt = ("下面是一段用凯撒密码（Caesar）加密的英文材料，%s。\n\n密文：\n%s\n\n%s" %
                          (how, ct, QUESTION))
                steps = [{"method": "caesar", "shift": shift}]
            elif kind == "atbash":
                ct = dc._atbash(plain)
                prompt = ("下面是一段用 Atbash（字母表反向替换）加密的英文材料。\n\n密文：\n%s\n\n%s" % (ct, QUESTION))
                steps = [{"method": "atbash"}]
            elif kind == "affine":
                a = rng.choice([3, 5, 7, 9, 11, 15, 17, 19, 21, 23, 25])
                b = rng.randrange(26)
                ct = affine_enc(plain, a, b)
                prompt = ("下面是一段仿射密码（Affine）密文。加密公式为 E(x)=(a*x+b) mod 26（A=0），"
                          "其中 a=%d，b=%d。\n\n密文：\n%s\n\n%s" % (a, b, ct, QUESTION))
                steps = [{"method": "affine", "key": "%d,%d" % (a, b)}]
            elif kind == "railfence":
                rails = rng.choice([3, 4, 5])
                ct = rail_encrypt(plain, rails)
                prompt = ("下面是一段栅栏密码（Rail Fence）密文，栅栏数（rails）为 %d。\n\n密文：\n%s\n\n%s" %
                          (rails, ct, QUESTION))
                steps = [{"method": "railfence", "key": str(rails)}]
            elif kind == "vigenere":
                key = rng.choice(["LEMON", "ORBIT", "CIPHER", "GLASS", "NORTH", "RIVER"])
                ct = vigenere_enc(plain, key)
                prompt = ("下面是一段维吉尼亚密码（Vigenere）密文，密钥为 %s。\n\n密文：\n%s\n\n%s" %
                          (key, ct, QUESTION))
                steps = [{"method": "vigenere", "key": key}]
            elif kind in ("hill_matrix", "hill_crib"):
                A = random_hill_key(rng)
                ct = hill_encrypt(plain, A)
                ks = key_str(A)
                if kind == "hill_matrix":
                    prompt = ("下面是一段字节 Hill 密码密文。明文按 UTF-8 转成整数列表，每 4 个字节一组，"
                              "用下面 4x4 加密矩阵逐块在模 256 下相乘，再把密文字节做 Base64 编码。\n"
                              "加密矩阵（按行）：%s\n\n密文（Base64）：\n%s\n\n%s" % (ks, ct, QUESTION))
                    steps = [{"method": "hill", "key": ks}]
                else:
                    # Pick a 16-byte plaintext block (aligned to the 4-byte
                    # encryption blocks) that is invertible and does not contain
                    # the answer word. It is a genuine known-plaintext crib.
                    pb = plain.encode("utf-8")
                    crib = None
                    for off in range(0, len(pb) - 15, 4):
                        sl = pb[off:off + 16]
                        if word.encode("ascii") in sl:
                            continue
                        if not (sl[:1].isalnum() and sl[-1:].isalnum()):
                            continue
                        P = [[sl[k * 4 + r] for k in range(4)] for r in range(4)]
                        if dc._det_int(P) % 2:
                            crib = sl.decode("utf-8")
                            break
                    if crib is None:
                        # Some English templates have only even-parity aligned
                        # blocks before the word. Append a harmless audit suffix
                        # and find a block there (the answer word stays hidden).
                        import string as _string
                        for _ in range(200):
                            suffix = " Audit code " + "".join(
                                rng.choice(_string.ascii_uppercase) for _ in range(8)) + "."
                            cand = plain + suffix
                            pcb = cand.encode("utf-8")
                            found = None
                            for off in range(0, len(pcb) - 15, 4):
                                sl = pcb[off:off + 16]
                                if word.encode("ascii") in sl:
                                    continue
                                if not (sl[:1].isalnum() and sl[-1:].isalnum()):
                                    continue
                                P = [[sl[k * 4 + r] for k in range(4)] for r in range(4)]
                                if dc._det_int(P) % 2:
                                    found = sl.decode("utf-8")
                                    break
                            if found:
                                plain, crib = cand, found
                                ct = hill_encrypt(plain, A)
                                break
                    if crib is None:
                        raise RuntimeError("no invertible non-answer crib for " + str(qi))
                    prompt = ("下面是一段字节 Hill 密码密文（UTF-8 字节、4 字节一块、模 256、Base64）。"
                              "加密矩阵没有给出。已知原明文在块对齐位置包含这 16 个字节的连续片段（原样，含空格和大小写）："
                              "「%s」。\n\n密文（Base64）：\n%s\n\n%s" % (crib, ct, QUESTION))
                    steps = [{"method": "hill", "key": crib, "shift": 4}]
            elif kind == "layered":
                shift = rng.choice([5, 7, 9, 11])
                ct = base64.b64encode(dc._rot_alpha(plain, shift).encode("utf-8")).decode("ascii")
                prompt = ("这串材料先用凯撒密码（Caesar）加密，每个字母向前移动 %d 位（shift=%d），"
                          "再整体做了 Base64 编码。\n\n密文：\n%s\n\n%s" % (shift, shift, ct, QUESTION))
                steps = [{"method": "base64"}, {"method": "caesar", "shift": shift}]
            elif kind == "bacon":
                plain = word
                ct = bacon_enc(word)
                prompt = ("下面是一段 Bacon 密码密文：每 5 个 A/B 代表一个字母（A=0，B=1）。\n\n密文：\n%s\n\n%s" %
                          (ct, QUESTION))
                steps = [{"method": "bacon"}]
            elif kind == "polybius":
                plain = word
                ct = polybius_enc(word)
                prompt = ("下面是一段 Polybius 方阵密码。方阵为 ABCDEFGHIKLMNOPQRSTUVWXYZ，行列从 1 开始，"
                          "每两个数字代表一个字母。\n\n密文：\n%s\n\n%s" % (ct, QUESTION))
                steps = [{"method": "polybius"}]
            elif kind == "morse":
                plain = word
                ct = morse_enc(word)
                prompt = ("下面是一段摩斯电码（字母之间用空格，没有标点）。\n\n密文：\n%s\n\n%s" % (ct, QUESTION))
                steps = [{"method": "morse"}]
            elif kind == "a1z26":
                plain = word
                ct = a1z26_enc(word)
                prompt = ("下面是一段 A1Z26 编码（A=1，B=2，…，Z=26，数字之间有空格）。\n\n密文：\n%s\n\n%s" %
                          (ct, QUESTION))
                steps = [{"method": "a1z26"}]
            else:
                raise ValueError(kind)
            rec.update({"prompt": prompt, "ciphertext": ct, "plaintext": plain,
                        "solution": steps, "format": "uppercase_word"})
            out.append(rec)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    counts = {}
    for r in out:
        counts[r["family"]] = counts.get(r["family"], 0) + 1
    with open(MANIFEST, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"dataset": os.path.basename(OUT), "seed": SEED, "total": len(out),
                   "counts": counts, "note": "plaintext/solution only for audit; agent prompt excludes them"},
                  f, ensure_ascii=False, indent=2)
    print("wrote", OUT, len(out), "records")
    print("families:", counts)


if __name__ == "__main__":
    main()
