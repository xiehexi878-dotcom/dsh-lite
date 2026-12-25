# -*- coding: utf-8 -*-
"""dsh-lite 的密码学小工具。

只做“能验证、能逆回去”的变换：编码解码、经典换位/代换、简单 XOR 等。
不是安全软件，也不碰线上系统，就是课上的解密题用的。
"""

import base64
import binascii
import codecs
import html
import math
import re
import string
import urllib.parse
from collections import Counter

LOWER = string.ascii_lowercase
UPPER = string.ascii_uppercase

_MORSE = {
    ".-": "A", "-...": "B", "-.-.": "C", "-..": "D", ".": "E", "..-.": "F",
    "--.": "G", "....": "H", "..": "I", ".---": "J", "-.-": "K", ".-..": "L",
    "--": "M", "-.": "N", "---": "O", ".--.": "P", "--.-": "Q", ".-.": "R",
    "...": "S", "-": "T", "..-": "U", "...-": "V", ".--": "W", "-..-": "X",
    "-.--": "Y", "--..": "Z", "-----": "0", ".----": "1", "..---": "2",
    "...--": "3", "....-": "4", ".....": "5", "-....": "6", "--...": "7",
    "---..": "8", "----.": "9", ".-.-.-": ".", "--..--": ",", "..--..": "?",
    ".----.": "'", "-.-.--": "!", "-..-.": "/", "-.--.": "(", "-.--.-": ")",
    ".-...": "&", "---...": ":", "-.-.-.": ";", "-...-": "=", ".-.-.": "+",
    "-....-": "-", "..--.-": "_", ".-..-.": '"', "...-..-": "$", ".--.-.": "@",
}

_COMMON = set("""the and to of in that it for you this with on as are be by not or from
at which an have was is will can if we they their has had but all one more when what who how
why where into than then them these there here about would could should may might must does
do our your its his her he she were been being find flag answer key secret message crypto
cipher code decode hello world welcome congratulations password plaintext text result good
new first use used using after before because also very make like time just know take see
most only over such some well way even many much both through between should thing right
still while another each those said got may might""".split())

_COMMON_CJK = set("的一是在不了有和人这中大为上个国我以要他时来用们生到作地于出就分对成会可主发年动同工也能下过子说产种面而方后多定行学法所民得经十三之进着等部度家电力里如水化高自二理起小物现实加量都两体制机当使点从业本去把性好应开它合还因由其些然前外天政四日那社义事平形相全表间样与关各重新线内数正心反你明看原又么利比或但质气第向道命此变条只没结解问意建月公无系军很情者最立代想已通并提直题党程展五果料象员革位入常文总次品式活设及管特件长求老头基资边流路级少图山统接知较将组见计别她手角期根论运农指几九区强放决西被干做必战先回则任取据处队南给色光门即保治北造百规热领七海口东导器压志世金增争济阶油思术极交受联什认六共权收证改清己美再采转更单风切打白教速花带安场身车例真务具万每目至达走积示议声报斗完类八离华名确才科张信马节话米整空元况今集温传土许步群广石记需段研界拉林律叫且究观越织装影算低持音众书布复容儿须际商非验连断深难近矿千周委素技备半办青省列习响约支般史感劳便团往酸历市克何除消构府称太准精值号率族维划选标写存候毛亲快效斯院查江型眼王按格养易置派层片始却专状育厂京识适属圆包火住调满县局照参红细引听该铁价严龙飞")

_EN_FREQ = {
    "a": .0817, "b": .0149, "c": .0278, "d": .0425, "e": .1270, "f": .0223,
    "g": .0202, "h": .0609, "i": .0697, "j": .0015, "k": .0077, "l": .0403,
    "m": .0241, "n": .0675, "o": .0751, "p": .0193, "q": .0010, "r": .0599,
    "s": .0633, "t": .0906, "u": .0276, "v": .0098, "w": .0236, "x": .0015,
    "y": .0200, "z": .0074,
}

_RAIL_OK = re.compile(r"^[A-Za-z .,!?'\"-]+$")
_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _rot_alpha(s, n):
    n %= 26
    out = []
    for c in s:
        if "a" <= c <= "z":
            out.append(chr(97 + (ord(c) - 97 + n) % 26))
        elif "A" <= c <= "Z":
            out.append(chr(65 + (ord(c) - 65 + n) % 26))
        else:
            out.append(c)
    return "".join(out)


def _atbash(s):
    out = []
    for c in s:
        if "a" <= c <= "z":
            out.append(chr(219 - ord(c)))
        elif "A" <= c <= "Z":
            out.append(chr(155 - ord(c)))
        else:
            out.append(c)
    return "".join(out)


def _rot47(s):
    return "".join(chr(33 + ((ord(c) - 33 + 47) % 94)) if 33 <= ord(c) <= 126 else c for c in s)


def _bytes_text(data):
    """bytes -> 看起来像文字的 str；读不成文字就返回 None。"""
    if not data:
        return None
    for enc in ("utf-8-sig", "utf-16"):
        try:
            s = data.decode(enc)
        except Exception:
            continue
        if s and _printable_ratio(s) >= 0.80:
            return s
    try:
        s = data.decode("latin-1")
        if _printable_ratio(s) >= 0.92:
            return s
    except Exception:
        pass
    return None


def _printable_ratio(s):
    if not s:
        return 0.0
    return sum(1 for c in s if c.isprintable() or c in "\n\r\t") / len(s)


def _score(s):
    """给候选明文打一个粗分，只用于排序。不是语言模型，只是统计小把戏。"""
    if not s:
        return -999.0
    t = s.strip()
    if not t:
        return -999.0
    n = len(t)
    printable = _printable_ratio(t)
    sc = printable * 20.0 - (1.0 - printable) * 300.0
    cjk = sum(1 for c in t if "\u4e00" <= c <= "\u9fff")
    ascii_letters = sum(1 for c in t if c.isascii() and c.isalpha())
    digits = sum(1 for c in t if c.isdigit())
    spaces = sum(1 for c in t if c.isspace())
    low = t.lower()
    if cjk:
        hits = sum(1 for c in t if c in _COMMON_CJK)
        ratio = hits / float(max(1, cjk))
        # 正常中文会大量出现“的一是在不了…”这些常用字；UTF-8 乱码产生的
        # 罕见汉字往往一个字都不在常用表里，不能按“有汉字”就给奖励。
        if cjk >= 2 and ratio >= 0.22:
            sc += min(60.0, cjk * 0.8) + hits * 1.8 + 10.0
            if ratio >= 0.5:
                sc += 10.0
        else:
            sc -= cjk * 2.5
    exotic = sum(1 for c in t if ord(c) > 127 and not ("\u4e00" <= c <= "\u9fff")
                 and c not in "，。！？；：、（）【】《》“”‘’—…·「」『』")
    sc -= exotic * 3.0
    if ascii_letters:
        sc += min(35.0, ascii_letters * 0.35)
        words = re.findall(r"[a-z]+", low)
        for w in words:
            if w in _COMMON:
                sc += 4.0 + min(3.0, len(w) / 4.0)
        # 不分词的明文（比如去掉了空格的栅栏）也照顾一下：常见词作为子串
        # 出现时给一点小加分（最多只算前 20 个不同的词，防止无限堆分）。
        subhits = 0
        for cw in _COMMON:
            if len(cw) >= 3 and cw in low:
                subhits += 1
                sc += 0.55 + min(0.6, len(cw) * 0.07)
                if subhits >= 20:
                    break
        for bg in ("th", "he", "in", "er", "an", "re", "on", "at", "en", "nd", "ti",
                   "es", "or", "te", "of", "ed", "is", "it", "al", "ar", "st", "to",
                   "nt", "ng", "se", "ha", "as", "ou", "io", "le", "ve", "co", "me",
                   "de", "hi", "ri", "ro", "ic", "ne", "ea", "ra", "ce", "li", "ch",
                   "ll", "be", "ma", "si", "om", "ur"):
            sc += min(5.0, low.count(bg) * 0.5)
        # 完全没空格的长字母串：像密文或 base64，加一点点罚分
        if spaces == 0 and ascii_letters > 20 and digits == 0:
            sc -= 6.0
        # 正常英文里空格大约占 1/6；给有合理空格的结果一点奖励
        if ascii_letters >= 8 and spaces > 0:
            sc += min(8.0, spaces * 0.8)
        toks = re.findall(r"[^\s]+", t)
        mixed = sum(1 for w in toks if re.search(r"[A-Za-z]", w) and re.search(r"\d", w))
        repeats = sum(1 for w in toks if w.isalpha() and len(w) >= 3 and len(set(w.lower())) <= 2)
        novowel = sum(1 for w in toks if w.isalpha() and len(w) >= 3 and not re.search(r"[aeiouy]", w.lower()))
        sc -= mixed * 2.2 + repeats * 2.0 + novowel * 0.8
        # 英文的字母频率卡方（越低越像英语）；只看足够长的纯字母结果
        if ascii_letters >= 20 and ascii_letters / max(1, n) > 0.55 and cjk == 0:
            cnt = {k: 0 for k in LOWER}
            for c in low:
                if c in cnt:
                    cnt[c] += 1
            chi = sum((cnt[k] - _EN_FREQ[k] * ascii_letters) ** 2 / (_EN_FREQ[k] * ascii_letters)
                      for k in LOWER)
            sc -= min(20.0, chi * 0.8)
        # 长串的大小写乱跳很反常
        up = sum(1 for c in t if c.isupper())
        if ascii_letters >= 12 and 0.18 < up / ascii_letters < 0.75:
            sc -= 5.0
    if digits and not cjk:
        sc += min(5.0, digits * 0.2)
    allowed_punct = set("{}_[]()-.,:;!?/'\"=+*&#%$@|~`")
    symbols = sum(1 for c in t if not c.isalnum() and not c.isspace() and c not in allowed_punct)
    sc -= symbols * 2.0
    if re.search(r"(?:flag|ctf|key|answer|secret|答案)\s*[\{:=]", low):
        sc += 35.0
    if "{" in t and "}" in t:
        sc += 8.0
    return sc


# ------------------------- 编码/简单密码 -------------------------

def _b64raw(s, url=False):
    t = "".join(s.split())
    if not t:
        return None
    if url:
        t = t.replace("-", "+").replace("_", "/")
    t += "=" * ((4 - len(t) % 4) % 4)
    try:
        return base64.b64decode(t, altchars=(b"-_" if url else None), validate=True)
    except (binascii.Error, ValueError):
        return None


def _b64decode(s, url=False):
    raw = _b64raw(s, url=url)
    if raw is None:
        return None
    return _bytes_text(raw)


def _binary_summary(raw):
    """base64/hex 解出来不是文字的时候，给模型一个有用的描述。"""
    n = max(1, len(raw))
    cnt = Counter(raw)
    ent = -sum((v / n) * math.log2(v / n) for v in cnt.values())
    sigs = [(b"PK\x03\x04", "zip"), (b"\x1f\x8b", "gzip"), (b"BZh", "bzip2"),
            (b"\xfd7zXZ\x00", "xz"), (b"\x28\xb5\x2f\xfd", "zstd"), (b"%PDF", "pdf"),
            (b"Salted__", "openssl-salted"), (b"age-encryption.org", "age"),
            (b"\x80", "python-pickle 可能")]
    fmt = next((nm for sg, nm in sigs if raw.startswith(sg)), "未知")
    return ("%d 字节二进制，不是可直接读的文字；前 32 字节 hex：%s；熵=%.2f/8；格式线索：%s。"
            "如果熵很高，后面多半还有压缩或加密，需要 key/算法提示。" %
            (len(raw), raw[:32].hex(), ent, fmt))


def _b32decode(s):
    t = "".join(s.split()).upper()
    if not t:
        return None
    t += "=" * ((8 - len(t) % 8) % 8)
    try:
        return _bytes_text(base64.b32decode(t, casefold=True))
    except (binascii.Error, ValueError):
        return None


def _hextotext(s):
    t = re.sub(r"[\s:_,-]", "", s)
    if not t or len(t) % 2 or not re.fullmatch(r"[0-9a-fA-F]+", t):
        return None
    try:
        return _bytes_text(bytes.fromhex(t))
    except Exception:
        return None


def _b58decode(s):
    t = "".join(s.split())
    if not t or any(c not in _B58 for c in t):
        return None
    n = 0
    for c in t:
        n = n * 58 + _B58.index(c)
    raw = b""
    if n:
        raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    pad = len(t) - len(t.lstrip("1"))
    return _bytes_text(b"\x00" * pad + raw)


def _binary(text):
    t = re.sub(r"\s", "", text)
    if not t or not re.fullmatch(r"[01]+", t) or len(t) % 8:
        return None
    return _bytes_text(bytes(int(t[i:i + 8], 2) for i in range(0, len(t), 8)))


def _octals(text):
    toks = re.findall(r"\d+", text)
    if not toks or not re.fullmatch(r"[\d\s,]+", text.strip()):
        return None
    try:
        vals = [int(x) for x in toks]
    except ValueError:
        return None
    if not vals or any(v < 0 or v > 511 for v in vals):
        return None
    # 3 位一组的典型八进制 ASCII
    if any(v > 255 for v in vals):
        return None
    return _bytes_text(bytes(vals))


def _decimalbytes(text):
    toks = re.findall(r"\d+", text)
    if not toks or not re.fullmatch(r"[\d\s,;+]+", text.strip()):
        return None
    try:
        vals = [int(x) for x in toks]
    except ValueError:
        return None
    if not vals or any(v > 255 for v in vals):
        return None
    return _bytes_text(bytes(vals))


def decode_morse(s):
    s = s.strip().replace("·", ".").replace("•", ".").replace("—", "-").replace("−", "-").replace("–", "-")
    if not s or not re.fullmatch(r"[.\-\s/|]+", s):
        return None
    s = s.replace("|", " / ")
    # 三个以上空格、斜杠、换行当作词间隔
    words = re.split(r"\s*/\s*|\s{2,}|\n+", s.strip())
    out_words = []
    for w in words:
        if not w.strip():
            continue
        codes = w.split()
        if not codes:
            continue
        letters = []
        for c in codes:
            if c not in _MORSE:
                return None
            letters.append(_MORSE[c])
        out_words.append("".join(letters))
    return " ".join(out_words) if out_words else None


def _a1z26(text):
    w = text.strip()
    if not re.fullmatch(r"[\d\s,;:.+\-]+", w) or not re.search(r"\d", w):
        return None
    # 先按常见分隔拆；纯数字不做猜测
    toks = re.findall(r"\d+", w)
    if not toks:
        return None
    if len(toks) == 1:
        # 例如 "121314" 不猜，交给别的工具
        return None
    vals = [int(x) for x in toks]
    if any(v < 1 or v > 26 for v in vals):
        return None
    return "".join(chr(64 + v) for v in vals)


def _bacon(text):
    t = text.strip()
    if not re.fullmatch(r"[AaBb\s/|]+", t):
        return None
    bits = "".join(c.upper() for c in t if c in "AaBb")
    if not bits or len(bits) % 5:
        return None
    out = []
    for i in range(0, len(bits), 5):
        code = bits[i:i + 5].replace("A", "0").replace("B", "1")
        v = int(code, 2)
        # 26 个字母的 Bacon 表
        out.append(chr(65 + v) if v < 26 else "?")
    return "".join(out)


def _polybius(text):
    toks = re.findall(r"\d+", text)
    if not toks or not re.fullmatch(r"\d+[\d\s,;:\-|]*", text.strip()):
        return None
    # 支持 44 23 这种两位一组；把 "4423" 也切成 44/23
    if len(toks) == 1 and len(toks[0]) % 2 == 0:
        toks = [toks[0][i:i + 2] for i in range(0, len(toks[0]), 2)]
    square = "ABCDEFGHIKLMNOPQRSTUVWXYZ"
    out = []
    for x in toks:
        if len(x) != 2 or not (1 <= int(x[0]) <= 5 and 1 <= int(x[1]) <= 5):
            return None
        out.append(square[(int(x[0]) - 1) * 5 + int(x[1]) - 1])
    return "".join(out) if out else None


_KB_ROWS = ["`1234567890-=", "qwertyuiop[]\\", "asdfghjkl;'", "zxcvbnm,./"]


def _keyboard_step(s, delta):
    mapping = {}
    for row in _KB_ROWS:
        for i, c in enumerate(row):
            j = i + delta
            if 0 <= j < len(row):
                mapping[c] = row[j]
                if c.isalpha():
                    mapping[c.upper()] = row[j].upper()
            if c.isalpha() and 0 <= j < len(row) and row[j].isalpha():
                mapping[c.upper()] = row[j].upper()
    return "".join(mapping.get(c, c) for c in s)


def _railfence_decrypt(cipher, rails):
    if rails < 2 or rails >= len(cipher):
        return None
    pattern = []
    r, d = 0, 1
    for _ in range(len(cipher)):
        pattern.append(r)
        if r == rails - 1:
            d = -1
        elif r == 0:
            d = 1
        r += d
    rows = [[] for _ in range(rails)]
    idx = 0
    for rr in range(rails):
        for i in range(len(cipher)):
            if pattern[i] == rr:
                rows[rr].append(cipher[idx])
                idx += 1
    return "".join(rows[pattern[i]].pop(0) for i in range(len(cipher)))


def _vigenere_decrypt(text, key):
    k = [ord(c) - 97 for c in key.lower() if "a" <= c.lower() <= "z"]
    if not k:
        return None
    out = []
    j = 0
    for c in text:
        if "a" <= c <= "z" or "A" <= c <= "Z":
            sh = k[j % len(k)]
            out.append(_rot_alpha(c, -sh))
            j += 1
        else:
            out.append(c)
    return "".join(out)


def _vigenere_crack(text, max_len=18):
    """按列卡方找 key，适合正常英文文章；短的 flag 未必稳。"""
    letters = [c for c in text if c.isascii() and c.isalpha()]
    if len(letters) < 12:
        return []
    cands = []
    for ln in range(1, min(max_len, len(letters) // 2) + 1):
        cols = [[] for _ in range(ln)]
        for i, ch in enumerate(letters):
            cols[i % ln].append(ch.lower())
        keys = []
        for col in cols:
            best = None
            for sh in range(26):
                score = 0.0
                for ch in col:
                    d = chr(97 + (ord(ch) - 97 - sh) % 26)
                    score += math.log(_EN_FREQ.get(d, 0.0001))
                if best is None or score > best[0]:
                    best = (score, sh)
            keys.append(best[1])
        key = "".join(chr(97 + k) for k in keys)
        dec = _vigenere_decrypt(text, key)
        cands.append((_score(dec), key, dec))
    cands.sort(key=lambda x: x[0], reverse=True)
    # 同一 key 的周期重复去掉
    seen = set()
    out = []
    for s, k, d in cands:
        if k in seen:
            continue
        seen.add(k)
        out.append((k, d))
        if len(out) >= 3:
            break
    return out


def _affine_dec(cipher, a, b):
    try:
        inv = pow(a, -1, 26)
    except ValueError:
        return None
    out = []
    for c in cipher:
        if "a" <= c <= "z":
            out.append(chr(97 + (inv * ((ord(c) - 97) - b)) % 26))
        elif "A" <= c <= "Z":
            out.append(chr(65 + (inv * ((ord(c) - 65) - b)) % 26))
        else:
            out.append(c)
    return "".join(out)


def _affine_candidates(cipher):
    out = []
    for a in (1, 3, 5, 7, 9, 11, 15, 17, 19, 21, 23, 25):
        for b in range(26):
            v = _affine_dec(cipher, a, b)
            if v:
                out.append((_score(v), a, b, v))
    out.sort(key=lambda x: x[0], reverse=True)
    return [(a, b, v) for _, a, b, v in out[:5]]


def _columnar_decrypt(text, key):
    """最小的列换位：按 key 的字母序读列。"""
    k = re.sub(r"[^A-Za-z]", "", key or "")
    if not k or not text:
        return None
    width = len(k)
    n = len(text)
    base, extra = divmod(n, width)
    order = sorted(range(width), key=lambda i: (k[i].lower(), i))
    cols = []
    pos = 0
    for idx in order:
        ln = base + (1 if idx < extra else 0)
        cols.append((idx, text[pos:pos + ln]))
        pos += ln
    colmap = {idx: s for idx, s in cols}
    plain = []
    for r in range(base + (1 if extra else 0)):
        for i in range(width):
            col = colmap[i]
            if r < len(col):
                plain.append(col[r])
    return "".join(plain)


def _rc4(key, data):
    """RC4/ARC4 流密码（加密解密同一个函数）。"""
    key = bytes(key)
    if not key:
        return None
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) & 255
        s[i], s[j] = s[j], s[i]
    out = bytearray()
    i = j = 0
    for b in data:
        i = (i + 1) & 255
        j = (j + s[i]) & 255
        s[i], s[j] = s[j], s[i]
        out.append(b ^ s[(s[i] + s[j]) & 255])
    return bytes(out)


# ------------------------- Hill 密码（字节模 256） -------------------------

def _det_int(A):
    n = len(A)
    if n == 1:
        return int(A[0][0])
    if n == 2:
        return int(A[0][0]) * int(A[1][1]) - int(A[0][1]) * int(A[1][0])
    total = 0
    for j in range(n):
        minor = [[A[r][cc] for cc in range(n) if cc != j] for r in range(1, n)]
        term = int(A[0][j]) * _det_int(minor)
        total += term if j % 2 == 0 else -term
    return total


def _matrix_inv256(A):
    n = len(A)
    d = _det_int(A)
    if d == 0 or math.gcd(d, 256) != 1:
        return None
    invd = pow(d % 256, -1, 256)
    adj = [[0] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            minor = [[A[r][cc] for cc in range(n) if cc != j]
                     for r in range(n) if r != i]
            md = _det_int(minor) if minor else 1
            adj[j][i] = (md if (i + j) % 2 == 0 else -md) % 256
    return [[(v * invd) % 256 for v in row] for row in adj]


def _parse_hill_key(key):
    nums = [int(x) % 256 for x in re.findall(r"-?\d+", str(key or ""))]
    if len(nums) < 4:
        return None
    n = int(round(len(nums) ** 0.5))
    if n * n != len(nums) or n < 2 or n > 12:
        return None
    return [nums[i * n:(i + 1) * n] for i in range(n)]


def _hill_direct(raw, A):
    n = len(A)
    if len(raw) % n:
        return "Hill 密文的字节数 %d 不是矩阵维度 %d 的倍数，先确认块大小。" % (len(raw), n)
    Minv = _matrix_inv256(A)
    if Minv is None:
        return "这个 Hill 矩阵在模256下不可逆（det 为偶数），不能唯一解密。"
    out = bytearray()
    for i in range(0, len(raw), n):
        blk = raw[i:i + n]
        for r in range(n):
            out.append(sum(Minv[r][c] * blk[c] for c in range(n)) % 256)
    text = _bytes_text(bytes(out))
    if text is not None:
        return text
    return "Hill 解出来不是合法 UTF-8（%d 字节，开头 %s）。可能 key 不对或块大小不对。" % (len(out), bytes(out[:24]).hex())


def _hill_phrase_attack(raw, phrase, sizes=None):
    """如果知道一段一定在明文里的连续短语，用它反推 Hill 矩阵（可指定块大小）。"""
    pb = phrase.encode("utf-8")
    for n in (tuple(sizes) if sizes else (2, 3, 4, 5, 6, 8)):
        if n * n > len(pb) or len(raw) % n:
            continue
        for off in range(0, len(pb) - n * n + 1):
            sl = pb[off:off + n * n]
            P = [[sl[k * n + r] for k in range(n)] for r in range(n)]
            Pinv = _matrix_inv256(P)
            if Pinv is None:
                continue
            for t in range(0, len(raw) - n * n + 1, n):
                cb = raw[t:t + n * n]
                C = [[cb[k * n + r] for k in range(n)] for r in range(n)]
                K = [[sum(C[r][z] * Pinv[z][c] for z in range(n)) % 256 for c in range(n)] for r in range(n)]
                Kinv = _matrix_inv256(K)
                if Kinv is None:
                    continue
                out = bytearray()
                for i in range(0, len(raw), n):
                    blk = raw[i:i + n]
                    for r in range(n):
                        out.append(sum(Kinv[r][c] * blk[c] for c in range(n)) % 256)
                try:
                    txt = out.decode("utf-8")
                except UnicodeDecodeError:
                    continue
                if all(ch.isprintable() or ch in "\r\n\t" for ch in txt):
                    return ("用了%s字节窗口、%d 维，恢复出加密矩阵 K=%s\n明文：\n%s" %
                            (len(sl), n, K, txt[:3000]))
    return None


# ------------------------- 子串解包的自动候选 -------------------------

def _simple_candidates(text):
    """返回 [(方法说明, 解出来的字符串)]，只做一层。"""
    t = text.strip()
    out = []

    def add(name, val):
        if val and val.strip() and val.strip() != t:
            out.append((name, val.strip()))

    # 编码类
    for urlflag in (False, True):
        v = _b64decode(t, url=urlflag)
        if v:
            add("base64url" if urlflag else "base64", v)
    v = _b32decode(t)
    if v:
        add("base32", v)
    v = _hextotext(t)
    if v:
        add("hex", v)
    if re.search(r"%[0-9A-Fa-f]{2}", t):
        add("url", urllib.parse.unquote_plus(t))
    if "&" in t and ";" in t:
        add("html", html.unescape(t))
    if "\\u" in t or "\\x" in t:
        try:
            add("unicode", codecs.decode(t, "unicode_escape"))
        except Exception:
            pass
    if re.fullmatch(r"[.\-\s/|·•—−–]+", t) and "." in t and ("-" in t or "−" in t or "—" in t):
        v = decode_morse(t)
        if v:
            add("morse", v)
    if re.fullmatch(r"[01\s]+", t) and len(re.sub(r"\s", "", t)) >= 8:
        v = _binary(t)
        if v:
            add("binary", v)
    if re.fullmatch(r"[0-9a-fA-F\s:]+", t) and " " in t and t.count(" ") >= 2:
        v = _hextotext(t)
        if v:
            add("hex(空格)", v)
    v = _a1z26(t)
    if v:
        add("A1Z26", v)
    v = _bacon(t)
    if v:
        add("bacon", v)
    v = _polybius(t)
    if v:
        add("polybius", v)
    if re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{10,}", t):
        v = _b58decode(t)
        if v:
            add("base58", v)

    # 经典密码
    add("rot13", _rot_alpha(t, 13))
    add("atbash", _atbash(t))
    add("rot47", _rot47(t))
    add("reverse", t[::-1])
    add("keyboard←", _keyboard_step(t, -1))
    add("keyboard→", _keyboard_step(t, 1))
    for sh in range(1, 26):
        add("caesar(-%d)" % sh, _rot_alpha(t, -sh))
    if _RAIL_OK.match(t) and 6 <= len(t) <= 300:
        for rails in range(2, 9):
            v = _railfence_decrypt(t, rails)
            if v:
                add("railfence(%d)" % rails, v)
    if sum(1 for c in t if c.isalpha()) >= 12 and len(t) <= 600:
        for key, val in _vigenere_crack(t):
            add("vigenere自动(key=%s)" % key, val)
    return out


def auto_crack(text, max_depth=4, top=12):
    text = text.strip()
    if not text:
        return "密文是空的，把题目里的字符串原样贴进来再试。"
    n = len(text)
    cjk = sum(1 for c in text if "\u4e00" <= c <= "\u9fff")
    printish = _printable_ratio(text)
    head = "输入：%d 个字符；可打印 %.0f%%；汉字 %d 个。\n" % (n, printish * 100, cjk)
    if n == 1:
        head += "只有 1 个字符，看看是不是 A1Z26 或单字符 ROT。\n"
    # 先看一眼“最像编码”的两层：base64/hex 解下去是不是二进制。
    # 这类不能直接读的东西要明说，别让模型在一堆 caesar 噪声里浪费时间。
    raw0 = None
    how0 = ""
    clean_hex = re.sub(r"[\s:,-]", "", text)
    if (len(clean_hex) >= 4 and len(clean_hex) % 2 == 0
            and re.fullmatch(r"[0-9a-fA-F\s:,-]+", text)):
        try:
            raw0 = bytes.fromhex(clean_hex)
            how0 = "hex"
        except Exception:
            raw0 = None
    if raw0 is None:
        compact = "".join(text.split())
        # 纯大写的 Caesar 密文也常常“恰好”是合法 base64；加一点门限，
        # 至少要够长，并且看起来有 base64 常见的大小写/数字/+/= 混用。
        looks64 = (len(compact) >= 16 and re.fullmatch(r"[A-Za-z0-9+/=_-]+", compact)
                   and (re.search(r"[0-9+/=_-]", compact)
                        or (any(c.islower() for c in compact) and any(c.isupper() for c in compact))))
        if looks64:
            raw0 = _b64raw(text)
            how0 = "base64"
    if raw0 is not None and _bytes_text(raw0) is None:
        head += "（这串 %s 能解出 %s）\n" % (how0, _binary_summary(raw0))
    seen = {text}
    frontier = [(text, "输入")]
    allnodes = []
    for depth in range(1, max_depth + 1):
        nxt = []
        for cur, path in frontier:
            for meth, val in _simple_candidates(cur):
                v = val.strip()
                if not v or v in seen or len(v) > 8000:
                    continue
                seen.add(v)
                np = path + " -> " + meth
                allnodes.append((_score(v), np, v))
                nxt.append((v, np))
        if not nxt:
            break
        nxt.sort(key=lambda x: _score(x[0]), reverse=True)
        frontier = nxt[:14]
    if not allnodes:
        return head + "常见的一层变换（base64/hex/rot13/caesar/morse/railfence 等）都没解出可读文字。\n可以试试 crypto(method=..., key=...) 单项：比如 vigenere 要 key，xor 可带 key；或者把原题里给的提示也贴进来。"

    direct = [x for x in allnodes if x[1].count(" -> ") == 1]
    direct.sort(key=lambda x: x[0], reverse=True)
    allnodes.sort(key=lambda x: x[0], reverse=True)
    lines = [head + "自动试出的候选（可能只是候选，自己再看哪个像正常话）：",
             "【一层直解】"]
    shown_vals = set()

    def show(items, limit):
        k = 0
        for sc, path, val in items:
            if val in shown_vals:
                continue
            shown_vals.add(val)
            one = re.sub(r"\s+", " ", val).strip()
            if len(one) > 240:
                one = one[:239] + "…"
            lines.append("- [%s] %s\n  %s" % ("%.0f" % sc, path, one))
            k += 1
            if k >= limit:
                break

    show(direct, 8)
    lines.append("【多层组合】")
    show(allnodes, top)
    lines.append("若上面的都很怪：给我一点提示（比如 key、位移、栅栏数），或者指定方法再试。")
    return "\n".join(lines)[:5000]


# ------------------------- 单独的方法 -------------------------

def _format_candidates(prefix, items):
    lines = []
    for i, (label, val) in enumerate(items, 1):
        one = val if len(val) <= 500 else val[:499] + "…"
        lines.append("%d. %s\n   %s" % (i, label, one))
    return "\n".join(lines)


def crypto(text, method="auto", key="", shift=None):
    """密码学解码入口。text 必填，method 默认 auto。"""
    t = "" if text is None else str(text)
    m = (method or "auto").strip().lower().replace("-", "_").replace(" ", "_")
    if not t.strip():
        return "text 是空的；把题目里的密文/编码原样贴进来。"
    if m in ("auto", "crack", "solve", "detect", "自动"):
        return auto_crack(t)

    if m in ("analyze", "analyse", "info", "分析"):
        letters = [c.lower() for c in t if c.isalpha()]
        out = ["长度 %d；字母 %d 个；数字 %d 个；空格 %d 个；汉字 %d 个。" %
               (len(t), len(letters), sum(c.isdigit() for c in t), sum(c.isspace() for c in t),
                sum("\u4e00" <= c <= "\u9fff" for c in t))]
        out.append("字符集：%s" % "".join(sorted(set(t))[:120]))
        if letters:
            from collections import Counter
            out.append("字母频率最高：" + " ".join("%s=%d" % (k, v) for k, v in Counter(letters).most_common(10)))
            if len(letters) >= 4:
                n = len(letters)
                ic = sum(v * (v - 1) for v in Counter(letters).values()) / (n * (n - 1))
                out.append("重合指数 IC=%.3f（英语通常约 0.066，维吉尼亚会更低）" % ic)
        out.append("建议：不知道是什么就 crypto(method=\"auto\")；纯字母先试 caesar/atbash/vigenere；带 = 试 base64；0/1 试 binary；点横试 morse。")
        return "\n".join(out)

    if m in ("base64", "b64"):
        raw = _b64raw(t)
        if raw is None:
            return "base64 解码失败（有非法字符/长度不对）。"
        return _bytes_text(raw) or ("base64 本身能解开，但" + _binary_summary(raw))
    if m in ("base64url", "b64url"):
        raw = _b64raw(t, url=True)
        if raw is None:
            return "base64url 解码失败。"
        return _bytes_text(raw) or ("base64url 本身能解开，但" + _binary_summary(raw))
    if m in ("base32", "b32"):
        v = _b32decode(t)
        return v if v else "base32 解码失败。"
    if m in ("hex", "base16", "十六进制"):
        clean = re.sub(r"[\s:_,-]", "", t)
        if not clean or len(clean) % 2 or not re.fullmatch(r"[0-9a-fA-F]+", clean):
            return "hex 解码失败（要偶数位的 0-9a-f，可带空格）。"
        raw = bytes.fromhex(clean)
        return _bytes_text(raw) or ("hex 本身能解开，但" + _binary_summary(raw))
    if m in ("base58", "b58"):
        v = _b58decode(t)
        return v if v else "base58 解码失败。"
    if m in ("base85", "ascii85", "a85"):
        try:
            raw = base64.a85decode(t, adobe=True if t.startswith("<~") else False)
            return _bytes_text(raw) or repr(raw[:200])
        except Exception as e:
            return "base85 解码失败：%s" % str(e)[:120]
    if m in ("url", "urlencode", "url_decode", "百分号编码"):
        return urllib.parse.unquote_plus(t)
    if m in ("html", "htmlentity"):
        return html.unescape(t)
    if m in ("unicode", "escape"):
        try:
            return codecs.decode(t, "unicode_escape")
        except Exception as e:
            return "unicode 转义解码失败：%s" % str(e)[:120]
    if m == "morse":
        v = decode_morse(t)
        return v if v else "morse 解不了：只收点、横、空格和 /；字母之间用空格，词之间用 / 或两个空格。"
    if m in ("binary", "bin"):
        v = _binary(t)
        return v if v else "binary 解不了：需要只含 0/1，去掉空格后长度是 8 的倍数。"
    if m in ("octal", "oct"):
        v = _octals(t)
        return v if v else "octal 解不了：给空格分隔的三位八进制，或 0-255 的十进制字节。"
    if m in ("decimal", "decbytes"):
        v = _decimalbytes(t)
        return v if v else "decimal 解不了：给空格分隔的 0-255 十进制字节。"
    if m in ("a1z26", "az", "numbers", "数字字母"):
        v = _a1z26(t)
        return v if v else "A1Z26 解不了：需要空格/连字符分隔的 1~26 数字（1=A）。"
    if m in ("bacon", "培根"):
        v = _bacon(t)
        return v if v else "bacon 解不了：需要 A/B 字母，去掉空格后每 5 个一组。"
    if m in ("polybius", "波利比奥斯", "tap"):
        v = _polybius(t)
        return v if v else "polybius 解不了：需要两位一组的 11~55（1~5 行列）。"
    if m in ("rot13", "rot_13"):
        return _rot_alpha(t, 13)
    if m == "rot47":
        return _rot47(t)
    if m == "atbash":
        return _atbash(t)
    if m == "reverse":
        return t[::-1]
    if m in ("keyboard", "键盘"):
        return "左移一格：\n%s\n右移一格：\n%s" % (_keyboard_step(t, -1), _keyboard_step(t, 1))
    if m in ("caesar", "凯撒", "rot", "shift"):
        try:
            sh = int(shift) if shift not in (None, "") else None
        except Exception:
            sh = None
        if sh is not None:
            return "shift=%d 解密：\n%s" % (sh, _rot_alpha(t, -sh))
        cands = [("shift %d -> %s" % (sh, _rot_alpha(t, -sh)), _rot_alpha(t, -sh)) for sh in range(1, 26)]
        cands.sort(key=lambda x: _score(x[1]), reverse=True)
        return "没给位移，按英语像不像排的前 8 个（shift 是加密时的前移量）：\n" + "\n".join("%d. %s" % (i + 1, x[0]) for i, x in enumerate(cands[:8]))
    if m in ("affine", "仿射"):
        nums = re.findall(r"-?\d+", str(key or ""))
        if len(nums) >= 2:
            a, b = int(nums[0]), int(nums[1])
            if math.gcd(a, 26) != 1:
                return "affine 的 a=%d 和 26 不互素，不能唯一解密。" % a
            return _affine_dec(t, a, b % 26) or "affine 参数不对。"
        if len(nums) == 1:
            return "选了 a=%s，还需要 b；请用 key=\"a,b\"（例如 key=\"5,8\"）。" % nums[0]
        cands = _affine_candidates(t)
        return "affine 自动试（a,b）。按像不像排的前 5：\n" + _format_candidates("", [("a=%d,b=%d" % (a, b), v) for a, b, v in cands])
    if m in ("railfence", "rail", "栅栏"):
        try:
            rails = int(key) if key not in (None, "") else None
        except Exception:
            rails = None
        if rails:
            return _railfence_decrypt(t, rails) or "railfence 参数不对（rails 要 2..长度-1）。"
        vals = []
        for r in range(2, 11):
            v = _railfence_decrypt(t, r)
            if v:
                vals.append((_score(v), "rails=%d" % r, v))
        vals.sort(key=lambda x: x[0], reverse=True)
        return "railfence 没给 rails 时按像不像排：\n" + _format_candidates("", [(a, b) for _, a, b in vals[:6]])
    if m in ("vigenere", "维吉尼亚"):
        k = re.sub(r"[^A-Za-z]", "", key or "")
        if k:
            return _vigenere_decrypt(t, k) or "vigenere key 不对。"
        got = _vigenere_crack(t)
        if not got:
            return "vigenere 自动破解需要的字母太少；给 key 再试。"
        return "vigenere 自动猜的 key：" + __import__("json").dumps([k for k, _ in got], ensure_ascii=False) + "\n" + "\n".join("%s: %s" % (k, v) for k, v in got)
    if m in ("columnar", "column", "列换位"):
        v = _columnar_decrypt(t, key)
        return v or "columnar 需要 key（列顺序的文字）和密文。"
    if m in ("rc4", "arc4"):
        if not key:
            return "rc4 需要 key（key 是文字或 hex）。"
        hx = re.sub(r"[\s,:-]", "", t)
        if hx and len(hx) % 2 == 0 and re.fullmatch(r"[0-9a-fA-F]+", hx):
            raw = bytes.fromhex(hx)
        else:
            raw = _b64raw(t)
            if raw is None:
                raw = t.encode("utf-8")
        kb = re.sub(r"[\s,:-]", "", str(key))
        try:
            kb = bytes.fromhex(kb) if kb and len(kb) % 2 == 0 and re.fullmatch(r"[0-9a-fA-F]+", kb) else str(key).encode("utf-8")
        except Exception:
            kb = str(key).encode("utf-8")
        out = _rc4(kb, raw)
        return _bytes_text(out) or ("rc4 解出来不是文字：" + _binary_summary(out))
    if m in ("xor", "异或"):
        sources = []
        hx = re.sub(r"[\s,:-]", "", t)
        if hx and len(hx) % 2 == 0 and re.fullmatch(r"[0-9a-fA-F]+", hx):
            sources.append(("hex输入", bytes.fromhex(hx)))
        b64raw = _b64raw(t)
        if b64raw is not None and len(b64raw) >= 4 and len(t) >= 8:
            sources.append(("base64输入", b64raw))
        sources.append(("文本输入", t.encode("utf-8")))
        if key:
            kk = re.sub(r"[\s,:-]", "", str(key))
            try:
                kb = bytes.fromhex(kk) if re.fullmatch(r"[0-9a-fA-F]+", kk) and len(kk) % 2 == 0 else str(key).encode("utf-8")
            except Exception:
                kb = str(key).encode("utf-8")
            outs = []
            for label, raw in sources:
                out = bytes(b ^ kb[i % len(kb)] for i, b in enumerate(raw))
                s = _bytes_text(out)
                if s:
                    outs.append((_score(s), label, s))
            if outs:
                outs.sort(key=lambda x: x[0], reverse=True)
                return outs[0][2]
            return "xor 用这个 key 没解出可读文字（key 要 hex 或文字；密文可以是 hex、base64 或原文本）。"
        vals = []
        for label, raw in sources:
            if len(raw) > 10000:
                continue
            for k in range(256):
                out = bytes(b ^ k for b in raw)
                s = _bytes_text(out)
                if s:
                    vals.append((_score(s), k, label, s))
        if not vals:
            return "xor 单字节暴力没解出可读文字；给一个 key 再试（key 可以是文字或 hex）。"
        vals.sort(key=lambda x: x[0], reverse=True)
        return "xor 单字节自动试（英文/中文）：\n" + _format_candidates("", [("key=0x%02x（%s）" % (k, label), s) for _, k, label, s in vals[:8]])
    if m in ("hill", "hill_cipher", "希尔"):
        hx = re.sub(r"[\s,:-]", "", t)
        raw = _b64raw(t)
        if raw is None and hx and len(hx) % 2 == 0 and re.fullmatch(r"[0-9a-fA-F]+", hx):
            raw = bytes.fromhex(hx)
        if raw is None:
            raw = t.encode("utf-8")
        A = _parse_hill_key(key)
        if A:
            return _hill_direct(raw, A)
        if key:
            sizes = None
            try:
                hint = int(shift) if shift is not None else None
                if hint is not None and 2 <= hint <= 16:
                    sizes = (hint,)
            except Exception:
                sizes = None
            got = _hill_phrase_attack(raw, key, sizes=sizes)
            if got:
                return got
            return ("把 key 当已知明文短语试了，没找到能解出合法 UTF-8 的位置/矩阵。"
                    " Hill 需要矩阵（如 key=\"3,3,2,5\"）或一段确实连续出现在明文里的短语（如 key=\"白杨站...\"）。")
        return ("Hill 密码需要 key：给加密矩阵（按行写，例如 key=\"3,3,2,5\" 或 3,3;2,5），"
                "或者给一段确定在明文里的连续短语（如 key=\"白杨站\"），我会用已知明文攻击反推矩阵。"
                " 不知道块大小时可先看密文字节数：4-byte 块重复多通常 n=4。")
    return "不认识的 method：%s。可用：auto、base64、base32、hex、base58、base85、url、html、unicode、morse、binary、octal、decimal、a1z26、bacon、polybius、rot13、rot47、atbash、reverse、keyboard、caesar、affine、railfence、vigenere、columnar、rc4、xor、hill、analyze。" % m


def crypto_tool_result(text, method="auto", key="", shift=None):
    """包一层，保证工具永远不会把异常扔回主循环。"""
    try:
        return crypto(text, method, key, shift)
    except Exception as e:
        return "crypto 解码出错：%s: %s" % (type(e).__name__, str(e)[:200])
