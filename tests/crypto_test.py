# -*- coding: utf-8 -*-
"""dsh_crypto 的自测：不联网，验证常见编码和经典密码能被正确解回来。"""

import base64
import os
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import dsh_crypto as c  # noqa: E402

passed = 0
failed = 0
B64 = base64.b64encode(b"flag{this_is_a_test}").decode()


def check(name, got, want):
    global passed, failed
    ok = want in got if isinstance(got, str) else got == want
    if not ok:
        failed += 1
        print("[FAIL]", name)
        print("   want:", repr(want)[:300])
        print("   got :", repr(got)[:600])
    else:
        passed += 1
        print("[PASS]", name, "->", repr(got)[:120].replace("\n", " "))


def affine_enc(s, a, b):
    out = []
    for ch in s:
        if "a" <= ch <= "z":
            out.append(chr(97 + (a * (ord(ch) - 97) + b) % 26))
        elif "A" <= ch <= "Z":
            out.append(chr(65 + (a * (ord(ch) - 65) + b) % 26))
        else:
            out.append(ch)
    return "".join(out)


# 直接方法
check("base64", c.crypto(B64, "base64"), "flag{this_is_a_test}")
check("base64url", c.crypto(B64, "base64url"), "flag{this_is_a_test}")
check("base32", c.crypto(base64.b32encode(b"flag{base32}").decode(), "base32"), "flag{base32}")
check("hex", c.crypto("666c61677b746573747d", "hex"), "flag{test}")
check("url", c.crypto(urllib.parse.quote("flag{url}"), "url"), "flag{url}")
check("rot13", c.crypto("uryyb jbeyq", "rot13"), "hello world")
check("atbash", c.crypto("gsrh rh z gvhg", "atbash"), "this is a test")
check("caesar shift", c.crypto("KHOOR ZRUOG", "caesar", shift=3), "HELLO WORLD")
check("caesar no shift", c.crypto("KHOOR ZRUOG", "caesar"), "HELLO WORLD")
check("morse", c.crypto(".... . .-.. .-.. --- / .-- --- .-. .-.. -..", "morse"), "HELLO WORLD")
check("binary", c.crypto("01001000 01100101 01101100 01101100 01101111", "binary"), "Hello")
check("a1z26", c.crypto("8 5 12 12 15", "a1z26"), "HELLO")
check("bacon", c.crypto("AABBB ABAAA", "bacon"), "HI")
check("polybius", c.crypto("44 23 15 43 15", "polybius"), "THESE")
check("affine direct", c.crypto(affine_enc("HELLO WORLD", 5, 8), "affine"), "HELLO WORLD")
check("affine with explicit key", c.crypto(affine_enc("HELLO WORLD", 5, 8), "affine", "5,8"), "HELLO WORLD")
check("railfence", c.crypto("WECRLTEERDSOEEFEAOCAIVDEN", "railfence", key="3"), "WEAREDISCOVEREDFLEEATONCE")
check("vigenere", c.crypto("LXFOPVEFRNHR", "vigenere", key="LEMON"), "ATTACKATDAWN")
check("keyboard", c.crypto(c._keyboard_step("hello world", 1), "keyboard"), "hello world")
raw = bytes(b ^ 0x55 for b in "flag{xor}".encode())
check("xor single", c.crypto(raw.hex(), "xor"), "flag{xor}")
check("xor single from base64", c.crypto(base64.b64encode(raw).decode(), "xor"), "flag{xor}")
check("rc4", c.crypto(base64.b64encode(c._rc4(b"secret", b"flag{rc4}")).decode(), "rc4", key="secret"), "flag{rc4}")
check("base64 binary info", c.crypto(base64.b64encode(bytes(range(256))).decode(), "base64"), "字节二进制")
check("rot47", c.crypto(c._rot47("flag{rot47}"), "rot47"), "flag{rot47}")
check("reverse", c.crypto("}desrever{", "reverse"), "{reversed}")

# Hill：4x4 字节矩阵；直接给矩阵、以及给一段已知明文短语两种解密路径。
SAMPLE_HILL_K = [[121, 66, 189, 242], [33, 6, 240, 132], [119, 98, 240, 243], [203, 77, 118, 77]]
SAMPLE_HILL_PT = "白杨站转来的行李包裹有多少件已办完签收手续？这是 Hill 测试。".encode("utf-8")
SAMPLE_HILL_PT += b" " * ((-len(SAMPLE_HILL_PT)) % 4)
SAMPLE_HILL_CIPHER = bytes(sum(SAMPLE_HILL_K[r][j] * SAMPLE_HILL_PT[i + j] for j in range(4)) % 256
                            for i in range(0, len(SAMPLE_HILL_PT), 4) for r in range(4))
SAMPLE_HILL_B64 = base64.b64encode(SAMPLE_HILL_CIPHER).decode()
SAMPLE_HILL_KEY = ";".join(",".join(map(str, row)) for row in SAMPLE_HILL_K)
check("hill direct", c.crypto(SAMPLE_HILL_B64, "hill", key=SAMPLE_HILL_KEY), "白杨站转来的行李包裹")
check("hill known phrase", c.crypto(SAMPLE_HILL_B64, "hill", key="白杨站转来的行李包裹"), "白杨站转来的行李包裹")
check("hill phrase with block hint", c.crypto(SAMPLE_HILL_B64, "hill", key="白杨站转来的行李包裹", shift=4), "白杨站转来的行李包裹")

# 自动：应给出候选；能直接识别出来的，正确明文应排在前面
check("auto caesar top", c.crypto("KHOOR ZRUOG", "auto"), "输入 -> caesar(-3)\n  HELLO WORLD")
check("auto atbash", c.crypto("gsrh rh z gvhg", "auto"), "this is a test")
check("auto base64", c.crypto(B64, "auto"), "flag{this_is_a_test}")
check("auto hex", c.crypto("666c61677b746573747d", "auto"), "flag{test}")
check("auto base32", c.crypto(base64.b32encode(b"flag{base32}").decode(), "auto"), "flag{base32}")
check("auto morse", c.crypto(".... . .-.. .-.. --- / .-- --- .-. .-.. -..", "auto"), "HELLO WORLD")
check("auto railfence", c.crypto("WECRLTEERDSOEEFEAOCAIVDEN", "auto"), "WEAREDISCOVEREDFLEEATONCE")
check("auto layered b64 caesar",
      c.crypto(base64.b64encode(c._rot_alpha("HELLO WORLD", 3).encode()).decode(), "auto"),
      "HELLO WORLD")
check("auto layered b64 hex",
      c.crypto(base64.b64encode(b"666c61677b746573747d").decode(), "auto"),
      "flag{test}")
check("analyze", c.crypto("hello hello", "analyze"), "重合指数")
check("unknown method", c.crypto("x", "whatever"), "不认识的 method")

print("---- 通过 %d，失败 %d ----" % (passed, failed))
sys.exit(1 if failed else 0)
