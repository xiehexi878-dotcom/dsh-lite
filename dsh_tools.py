# -*- coding: utf-8 -*-
"""dsh-lite 的工具：web_search / web_fetch / calculate / count_list / write_file /
crypto / skill / read_file / run_python。

搜索没有用任何收费 API，直接抓公开搜索页：先百度，失败就换 360。
这里只解析标题、链接、摘要，它们都来自真实页面，不是我编的。
"""

import ast
import math
import operator
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse

import dsh_http
import dsh_html
import dsh_crypto
import dsh_skills

# pypdf 是纯 Python 的，放在项目的 vendor/ 里，这样解压 zip 就能读 PDF 年报，
# 不用另外 pip install。没有 vendor 也照常运行（只是 PDF 读不了）。
_VENDOR_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor")
if os.path.isdir(_VENDOR_DIR) and _VENDOR_DIR not in sys.path:
    sys.path.insert(0, _VENDOR_DIR)

SEARCH_TIMEOUT = 12.0          # 单次 web_search 的总时限
FETCH_TIMEOUT = 14.0           # 单次 web_fetch 的总时限
FETCH_MAX_CHARS = 5200
SEARCH_TOP_K = 6

_SEARCH_CACHE = {}
_FETCH_CACHE = {}
_SEARCH_UA = dsh_http.USER_AGENT
_LAST_BAIDU_AT = 0.0
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))


def run_python(code, timeout=8.0):
    """Run a short Python snippet. This is the general fallback for custom
    algorithms (cipher experiments, parsing, table arithmetic, brute force)."""
    code = str(code or "").strip()
    if not code:
        return "code 不能为空。"
    if len(code) > 20000:
        return "代码太长了（最多 20000 字符），先精简一下。"
    try:
        limit = max(0.8, min(float(timeout), 60.0))
    except Exception:
        limit = 8.0
    # Make the project's dsh_crypto / dsh_skills importable when useful,
    # without changing the caller's process. Child inherits proxy/CA env.
    boot = "import sys as _dsh_sys\n_dsh_sys.path.insert(0, %r)\n" % PROJECT_ROOT
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    try:
        proc = subprocess.run(
            [sys.executable, "-u", "-X", "utf8", "-c", boot + code],
            cwd=os.getcwd(), env=env, input=b"",
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=limit,
        )
        out = proc.stdout.decode("utf-8", "replace")
        err = proc.stderr.decode("utf-8", "replace")
        text = ""
        if out:
            text += out
        if err:
            text += ("\n[stderr]\n" if text else "[stderr]\n") + err
        text = (text or "(没有输出)").strip()
        if proc.returncode != 0:
            text += "\n[exit code %d]" % proc.returncode
        return text[:5000] + ("\n…（输出已截断）" if len(text) > 5000 else "")
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        err = (e.stderr or b"").decode("utf-8", "replace") if isinstance(e.stderr, bytes) else (e.stderr or "")
        return ("Python 超时（%.1fs）。\n%s%s\n可以缩短循环或减小搜索范围。"
                % (limit, out[:1000], err[:1000]))
    except Exception as e:
        return "run_python 失败：%s: %s" % (type(e).__name__, str(e)[:200])


_CODE_ALIASES = {
    "py": "python", "python3": "python",
    "ps1": "powershell", "pwsh": "powershell",
    "js": "javascript", "jscript": "javascript", "node": "javascript",
    "cs": "csharp", "c#": "csharp",
    "rb": "ruby", "pl": "perl", "rs": "rust",
    "cmd": "batch", "vbs": "vbscript",
}


def _csc_exe():
    p = shutil.which("csc")
    if p:
        return p
    windir = os.environ.get("WINDIR", r"C:\Windows")
    for rel in (r"Microsoft.NET\Framework64\v4.0.30319\csc.exe",
                r"Microsoft.NET\Framework\v4.0.30319\csc.exe",
                r"Microsoft.NET\Framework64\v3.5\csc.exe"):
        cand = os.path.join(windir, rel)
        if os.path.isfile(cand):
            return cand
    return None


def available_code_languages():
    out = ["python"]
    if shutil.which("powershell") or shutil.which("pwsh"):
        out.append("powershell")
    if shutil.which("java"):
        out.append("java")
    if shutil.which("node") or shutil.which("cscript"):
        out.append("javascript")
    if _csc_exe():
        out.append("csharp")
    for lang, exe in (("ruby", "ruby"), ("perl", "perl"), ("php", "php"),
                      ("go", "go"), ("rust", "rustc"), ("vbscript", "cscript")):
        if shutil.which(exe) and lang not in out:
            out.append(lang)
    out.append("batch")
    return out


def _decode_console_bytes(b):
    if not b:
        return ""
    try:
        return b.decode("utf-8")
    except Exception:
        try:
            return b.decode("mbcs", "replace")
        except Exception:
            return b.decode("utf-8", "replace")


def run_code(code, language="python", timeout=8.0):
    """Run a small snippet in any common language that is installed locally."""
    code = str(code or "")
    if not code.strip():
        return "code 不能为空。"
    if len(code) > 30000:
        return "代码太长（最多 30000 字符），先精简。"
    lang = str(language or "python").strip().lower()
    lang = _CODE_ALIASES.get(lang, lang)
    if lang == "python":
        return run_python(code, timeout)
    available = available_code_languages()
    if lang not in available:
        return "本机没有可用的 %s 运行环境。当前可用：%s。可以改用 Python，或直接写思路。" % (
            language or lang, "、".join(available))
    try:
        limit = max(1.0, min(float(timeout), 60.0))
    except Exception:
        limit = 8.0
    tmp = tempfile.mkdtemp(prefix="dsh_code_", dir=os.getcwd())
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    start = time.time()
    deadline = start + limit
    try:
        def run_cmd(cmd):
            left = deadline - time.time()
            if left < 0.4:
                raise subprocess.TimeoutExpired(cmd, limit)
            return subprocess.run(cmd, cwd=os.getcwd(), env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  timeout=left)

        def as_text(p, prefix=""):
            out = _decode_console_bytes(p.stdout)
            err = _decode_console_bytes(p.stderr)
            s = prefix + out
            if err:
                s += ("\n[stderr]\n" if s else "[stderr]\n") + err
            s = (s or "(没有输出)").strip()
            if p.returncode != 0:
                s += "\n[exit code %d]" % p.returncode
            return s[:5000] + ("\n…（输出已截断）" if len(s) > 5000 else "")

        if lang == "powershell":
            exe = shutil.which("pwsh") or shutil.which("powershell")
            f = os.path.join(tmp, "main.ps1")
            with open(f, "w", encoding="utf-8-sig") as fh:
                fh.write("[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n"
                         "$OutputEncoding = [Console]::OutputEncoding\n" + code)
            p = run_cmd([exe, "-NoLogo", "-NoProfile", "-NonInteractive",
                         "-ExecutionPolicy", "Bypass", "-File", f])
            return as_text(p)
        if lang == "java":
            f = os.path.join(tmp, "Main.java")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(code)
            p = run_cmd([shutil.which("java"), "-Dfile.encoding=UTF-8", f])
            return as_text(p)
        if lang == "javascript":
            f = os.path.join(tmp, "main.js")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(code)
            if shutil.which("node"):
                p = run_cmd([shutil.which("node"), f])
            else:
                p = run_cmd([shutil.which("cscript"), "//nologo", "//E:JScript", f])
            return as_text(p)
        if lang == "csharp":
            exe_out = os.path.join(tmp, "program.exe")
            f = os.path.join(tmp, "Program.cs")
            with open(f, "w", encoding="utf-8-sig") as fh:
                fh.write(code)
            cp = run_cmd([_csc_exe(), "/nologo", "/out:" + exe_out, f])
            if cp.returncode != 0:
                return as_text(cp, "C# 编译失败：\n")
            p = run_cmd([exe_out])
            return as_text(p)
        if lang in ("ruby", "perl", "php"):
            f = os.path.join(tmp, "main." + {"ruby": "rb", "perl": "pl", "php": "php"}[lang])
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(code)
            p = run_cmd([shutil.which(lang), f])
            return as_text(p)
        if lang == "go":
            f = os.path.join(tmp, "main.go")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(code)
            p = run_cmd([shutil.which("go"), "run", f])
            return as_text(p)
        if lang == "rust":
            f = os.path.join(tmp, "main.rs")
            out = os.path.join(tmp, "program.exe")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(code)
            cp = run_cmd([shutil.which("rustc"), "-O", "-o", out, f])
            if cp.returncode != 0:
                return as_text(cp, "Rust 编译失败：\n")
            p = run_cmd([out])
            return as_text(p)
        if lang == "batch":
            f = os.path.join(tmp, "main.cmd")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(code)
            p = run_cmd([os.environ.get("COMSPEC", "cmd.exe"), "/c", f])
            return as_text(p)
        if lang == "vbscript":
            f = os.path.join(tmp, "main.vbs")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(code)
            p = run_cmd([shutil.which("cscript"), "//nologo", "//E:VBScript", f])
            return as_text(p)
        return "暂不支持 %s。" % lang
    except subprocess.TimeoutExpired as e:
        out = _decode_console_bytes(e.stdout)
        err = _decode_console_bytes(e.stderr)
        return ("%s 超时（%.1fs）。\n%s%s\n可以缩短循环、减少输入或换一种算法。"
                % (lang, limit, out[:1000], err[:1000]))
    except Exception as e:
        return "run_code 失败：%s: %s" % (type(e).__name__, str(e)[:200])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# 搜索：几个公开页面的解析
# ---------------------------------------------------------------------------

def _host(url):
    try:
        return (urllib.parse.urlsplit(url).hostname or "").lower()
    except Exception:
        return ""


def _clean_line(s):
    s = re.sub(r"\s+", " ", s or "").strip()
    return s


def _trim(s, n):
    s = _clean_line(s)
    return s if len(s) <= n else s[: max(0, n - 1)].rstrip() + "…"


def _snip(text, title, n=230):
    """把结果卡片的文字压成摘要：去标题、去常见按钮字。"""
    s = _clean_line(text)
    t = _clean_line(title)
    if t and s.startswith(t):
        s = s[len(t):].strip()
    else:
        i = s.find(t) if t else -1
        if i >= 0:
            s = (s[:i] + " " + s[i + len(t):]).strip()
    for junk in ("播报 暂停", "播报", "暂停", "收藏", "点赞", "已赞", "分享",
                 "复制", "打开APP", "百度APP", "下载APP", "立即下载", "反馈",
                 "举报", "广告", "免责声明"):
        s = s.replace(junk, " ")
    s = _clean_line(s)
    return _trim(s, n)


def parse_baidu(html):
    """百度普通搜索结果。2026 年页面里结果卡片 class 含 cosc-card。"""
    root = dsh_html.parse_html(html)
    out = []
    seen = set()
    for h in dsh_html.iter_nodes(root, tag="h3"):
        a = dsh_html.find_first(h, "a")
        if a is None:
            continue
        href = (a.get("href") or "").strip()
        if not (href.startswith("http://") or href.startswith("https://")):
            continue
        if "baidu.com/link" not in href:
            # 百度有时直接给出目标 URL
            if not href.startswith("http"):
                continue
        title = _clean_line(dsh_html.node_text(h))
        if not title or len(title) < 2:
            continue
        if "安全验证" in title:
            continue
        # 找最近的卡片容器
        card = h
        for anc in list(h.ancestors()):
            cl = (anc.get("class") or "") + " " + (anc.get("id") or "")
            if ("cosc-card" in cl or "c-container" in cl or "result " in cl + " "
                    or cl.strip() == "result"):
                card = anc
                break
        snip = _snip(dsh_html.node_text(card), title)
        if len(snip) < 6:
            # 有些卡片只有标题，摘要可能在相邻的 div。用卡片父节点的文字再试一次。
            if card.parent is not None:
                snip = _snip(dsh_html.node_text(card.parent), title, 160)
        key = href if href not in seen else None
        if key is None:
            continue
        seen.add(href)
        out.append({"title": _trim(title, 120), "url": href,
                    "snippet": snip, "engine": "百度"})
    return out


def parse_quark(html):
    """夸克搜索结果。优先找 qk-title-text，找不到就按外链去重兜底。"""
    root = dsh_html.parse_html(html)
    out = []
    seen = set()
    title_nodes = []
    for n in dsh_html.iter_nodes(root, max_nodes=60000):
        if isinstance(n, str):
            continue
        cl = " ".join(n.classes)
        if "qk-title-text" in cl or ("title-text" in cl and "qk-" in cl):
            title_nodes.append(n)

    def add(href, title, snippet):
        href = (href or "").strip()
        if not (href.startswith("http://") or href.startswith("https://")):
            return
        h = _host(href)
        if h.endswith("quark.sm.cn") or h.endswith("sm.cn") or h.endswith("uc.cn"):
            return
        if href in seen:
            return
        title = _clean_line(title)
        if len(title) < 2:
            return
        seen.add(href)
        out.append({"title": _trim(title, 120), "url": href,
                    "snippet": _trim(_clean_line(snippet), 240), "engine": "夸克"})

    for tn in title_nodes:
        # 标题文字节点外面最近的那个 <a>
        a = None
        cur = tn
        for _ in range(5):
            if cur is None:
                break
            if cur.tag == "a" and (cur.get("href") or "").strip():
                a = cur
                break
            cur = cur.parent
        if a is None:
            a = dsh_html.find_first(tn, "a")
            if a is not None and not (a.get("href") or "").strip():
                a = None
        if a is None:
            continue
        title = dsh_html.node_text(tn)
        # 找最近的卡片
        card = tn
        for anc in list(tn.ancestors()):
            cl = (anc.get("class") or "")
            if ("qk-card" in cl or "sc_structure" in cl or
                    (anc.get("data-sc") is not None)):
                card = anc
                break
        snip = ""
        # 优先找专门的摘要节点
        for n in dsh_html.iter_nodes(card, max_nodes=8000):
            cl = " ".join(n.classes)
            if any(k in cl for k in ("paragraph", "abstract", "summary", "desc")):
                txt = dsh_html.node_text(n)
                if len(txt) > len(snip):
                    snip = txt
        if not snip:
            snip = _snip(dsh_html.node_text(card), title)
        add(a.get("href") or "", title, snip)

    # 兜底：没有找到 qk-title-text（页面改版）就直接按外链去重，
    # 每个链接挑比较短的作为标题、较长的作为摘要。
    if len(out) < 2:
        groups = {}
        order = []
        for a in dsh_html.iter_nodes(root, tag="a", max_nodes=30000):
            href = (a.get("href") or "").strip()
            if not (href.startswith("http://") or href.startswith("https://")):
                continue
            h = _host(href)
            if h.endswith("quark.sm.cn") or h.endswith("sm.cn") or h.endswith("uc.cn"):
                continue
            txt = _clean_line(dsh_html.node_text(a))
            if len(txt) < 4:
                continue
            if href not in groups:
                groups[href] = []
                order.append(href)
            groups[href].append(txt)
        for href in order:
            texts = sorted(set(groups[href]), key=len)
            title = texts[0] if texts else ""
            if not (4 <= len(title) <= 100):
                title = (texts[1] if len(texts) > 1 else title)[:80]
            if len(title) < 4:
                continue
            longest = max(texts, key=len) if texts else ""
            add(href, title, longest)
            if len(out) >= SEARCH_TOP_K + 2:
                break
    return out


def parse_so(html):
    """360 搜索结果。真实网址藏在 a[data-mdurl] 里。"""
    root = dsh_html.parse_html(html)
    out = []
    seen = set()
    for h in dsh_html.iter_nodes(root, tag="h3"):
        title = _clean_line(dsh_html.node_text(h))
        if not title or len(title) < 3:
            continue
        if any(j in title for j in ("相关搜索", "其他人还搜了", "猜您关注", "相关软件",
                                     "相关机构", "相关音乐", "相关高校", "相关学校",
                                     "换一换", "更新时间")):
            continue
        a = dsh_html.find_first(h, "a")
        if a is None:
            continue
        href = (a.get("data-mdurl") or "").strip()
        if not href.startswith("http"):
            href = (a.get("href") or "").strip()
        if not href.startswith("http"):
            continue
        card = h
        for anc in list(h.ancestors()):
            cl = " " + (anc.get("class") or "") + " "
            if " res-list " in cl or " result " in cl:
                card = anc
                break
        snip = _snip(dsh_html.node_text(card), title)
        # “www.xxx.com反馈” 这种尾巴剪掉
        snip = re.sub(r"\s*[a-z0-9.\-]+\.[a-z]{2,6}反馈\s*$", "", snip, flags=re.I)
        if href in seen:
            continue
        seen.add(href)
        out.append({"title": _trim(title, 120), "url": href,
                    "snippet": _trim(snip, 240), "engine": "360"})
    return out


def _baidu_url(q):
    return "https://www.baidu.com/s?ie=utf-8&rn=10&wd=" + urllib.parse.quote_plus(q)


def _quark_url(q):
    return "https://quark.sm.cn/s?q=" + urllib.parse.quote_plus(q)


def _so_url(q):
    return "https://www.so.com/s?q=" + urllib.parse.quote_plus(q)


_ENGINES = {
    "baidu": ("百度", _baidu_url, parse_baidu),
    "quark": ("夸克", _quark_url, parse_quark),
    "so": ("360", _so_url, parse_so),
}


def _has_cjk(s):
    return bool(re.search(r"[\u3400-\u9fff]", s or ""))


def _format_results(query, results, source):
    results = [r for r in results
               if not dsh_http.is_bad_tls_url(r.get("url", ""))]
    if not results:
        return ("搜索：%s\n引擎：%s 的结果都指向 HTTPS 证书已过期/不可信的站点，已过滤。"
                "请换关键词，或直接 web_fetch 已知官网。" % (query, source))
    lines = ["搜索：%s" % query,
             "引擎：%s，返回 %d 条，下面列前 %d 条" % (
                 source, len(results), min(len(results), SEARCH_TOP_K))]
    for i, r in enumerate(results[:SEARCH_TOP_K], 1):
        lines.append("%d. %s" % (i, r["title"]))
        lines.append("   %s" % r["url"])
        if r.get("snippet"):
            lines.append("   摘要：%s" % r["snippet"])
    lines.append("请点开最相关的 1~2 个链接核对原文；摘要只是线索，可能过时。")
    return "\n".join(lines)


def _tavily_api_key():
    """Read a Tavily key from env or a small local config file.

    No key is ever written to the result/trace. A user can set
    TAVILY_API_KEY, or put `TAVILY_API_KEY=tvly-...` in .env / tavily_key.txt.
    """
    for name in ("TAVILY_API_KEY", "TAVILY_KEY"):
        v = (os.environ.get(name) or "").strip()
        if v:
            return v
    paths = [
        os.path.join(os.getcwd(), ".env"),
        os.path.join(os.getcwd(), "tavily_key.txt"),
        os.path.join(PROJECT_ROOT, ".env"),
        os.path.join(PROJECT_ROOT, "tavily_key.txt"),
        os.path.join(os.path.expanduser("~"), ".tavily_key"),
        os.path.join(os.path.expanduser("~"), ".env"),
    ]
    seen = set()
    for path in paths:
        if path in seen or not os.path.isfile(path):
            continue
        seen.add(path)
        try:
            if os.path.getsize(path) > 100000:
                continue
            with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if "=" in line and "TAVILY" in line.split("=", 1)[0].upper():
                        v = line.split("=", 1)[1].strip().strip('"').strip("'")
                        if v:
                            return v
                    elif path.endswith((".tavily_key", "tavily_key.txt")) and "=" not in line:
                        return line.strip('"').strip("'")
        except OSError:
            continue
    return ""


def _tavily_search(query, timeout=10.0, key=None):
    """Call Tavily Search. Returns (data, error); never includes the key in error."""
    key = key or _tavily_api_key()
    if not key:
        return None, "未配置 TAVILY_API_KEY"
    payload = {
        "query": str(query)[:400],
        "search_depth": (os.environ.get("TAVILY_SEARCH_DEPTH") or "advanced").strip().lower(),
        "max_results": 8,
        "include_answer": True,
        "topic": "general",
    }
    try:
        resp = dsh_http.post_json("https://api.tavily.com/search", payload, key,
                                  timeout=max(2.0, min(float(timeout), 30.0)),
                                  max_bytes=2 * 1024 * 1024)
    except Exception as e:
        return None, "Tavily 请求失败：%s" % str(e)[:160]
    if resp.status != 200:
        msg = ""
        try:
            import json as _json
            j = _json.loads(resp.body.decode("utf-8", "replace"))
            if isinstance(j, dict):
                det = j.get("detail")
                if isinstance(det, dict):
                    det = det.get("error") or det.get("message") or det
                msg = str(det or j.get("message") or j.get("error") or "")
        except Exception:
            pass
        msg = dsh_http.redact(msg or ("HTTP %s" % resp.status), key)[:200]
        return None, "Tavily HTTP %s：%s" % (resp.status, msg)
    try:
        import json as _json
        data = _json.loads(resp.body.decode("utf-8", "replace"))
    except Exception as e:
        return None, "Tavily 返回不是 JSON：%s" % str(e)[:120]
    raw = data.get("results") if isinstance(data, dict) else None
    results = []
    for r in (raw or []):
        if not isinstance(r, dict):
            continue
        url = str(r.get("url") or "").strip()
        title = _trim(str(r.get("title") or ""), 140)
        if not url.startswith("http") or not title:
            continue
        snippet = _trim(str(r.get("content") or r.get("snippet") or ""), 360)
        results.append({"title": title, "url": url, "snippet": snippet, "engine": "Tavily"})
        if len(results) >= SEARCH_TOP_K:
            break
    answer = str(data.get("answer") or "").strip() if isinstance(data, dict) else ""
    if not results and not answer:
        return None, "Tavily 没有返回可用结果"
    return {"results": results, "answer": answer}, None


def web_search(query, timeout=SEARCH_TIMEOUT):
    """返回一个可以直接塞进 tool 消息的字符串。"""
    global _LAST_BAIDU_AT
    q = _clean_line(query)[:300]
    if not q:
        return "搜索失败：query 不能为空。"
    ck = q.lower()
    if ck in _SEARCH_CACHE:
        return _SEARCH_CACHE[ck]
    started = time.time()
    deadline = started + max(2.0, min(float(timeout or SEARCH_TIMEOUT), SEARCH_TIMEOUT))
    errors = []

    # Tavily first when a key is configured. Its API answer + results are
    # usually much cleaner than scraping search-result HTML.
    if _tavily_api_key():
        remain = deadline - time.time()
        if remain > 1.8:
            # Leave part of the 12s web_search budget for the public-search
            # fallback if Tavily errors/times out.
            tav_budget = min(7.0, max(1.8, (remain - 0.2) * 0.62))
            data, herr = _tavily_search(q, timeout=tav_budget)
            if data:
                if data.get("results"):
                    text = _format_results(q, data["results"], "Tavily")
                else:
                    text = "搜索：%s\n引擎：Tavily，未返回结果列表，只返回了摘要。" % q
                if data.get("answer"):
                    text += "\nTavily 自动摘要（只是线索，仍以点开的原文为准）：\n" + data["answer"][:1200]
                _SEARCH_CACHE[ck] = text
                return text
            errors.append(herr or "Tavily 无结果")
            dsh_http.debug_log("SEARCH Tavily failed: %s" % str(herr)[:200])

    # 百度对中英文都还行，先试它；失败再换 360。
    # 注意：不要在这里用 curl 兜底夸克。Windows 自带 curl.exe 是 Schannel 版，
    # 不读 CURL_CA_BUNDLE/SSL_CERT_FILE；Runner 的临时 CA 下它的 TLS 握手会失败，
    # Runner 会直接判“无法验证 HTTPS 连接”并中止本题。所有 HTTPS 都走 urllib。
    # 360 偶尔会抽风超时，最后再给它一次机会；两次之间不加长等待，时间
    # 不够就自然跳过（整次 web_search 仍受 12 秒总预算限制）。
    order = ["baidu", "so", "so"]
    # 有些模型喜欢带 site: 限定。360 不支持这个语法，百度又容易弹验证，
    # 所以整句搜不到时把 site: 去掉再试一遍。
    queries = [q]
    m_site = re.search(r"\bsite\s*:\s*(\S+)\s*(.*)", q, re.I)
    if m_site:
        host, rest = m_site.group(1), m_site.group(2).strip()
        # 保留域名当普通关键词再搜，不然只搜“通知公告 2024年9月”会跑偏。
        for cand in ((host + " " + rest).strip(), rest):
            if cand and cand.lower() != q.lower() and cand not in queries:
                queries.append(cand)
    for qq in queries:
        for key in order:
            remain = deadline - time.time()
            if remain < 1.2:
                errors.append("%s：时间不够，跳过" % _ENGINES[key][0])
                break
            name, make_url, parser = _ENGINES[key]
            # 每个引擎最多给 6.5 秒，同时给后面的兜底留一点时间。
            one = min(remain - 0.2, 6.5 if not errors else 4.5)
            try:
                if key == "baidu":
                    # 连续猛敲百度容易被验证码拦；稍微隔开一点。
                    wait = _LAST_BAIDU_AT + 0.8 - time.time()
                    if wait > 0 and remain > wait + 1.2:
                        time.sleep(min(wait, remain - 1.2))
                    _LAST_BAIDU_AT = time.time()
                if key == "quark":
                    # 本机 urllib 访问夸克会挂，直接用 curl.exe。
                    resp = dsh_http.curl_get(make_url(qq), timeout=max(1.5, one))
                    body = resp.text()
                else:
                    resp = dsh_http.get(make_url(qq),
                                        headers={"Accept": "text/html,application/xhtml+xml",
                                                 "Referer": "https://www.baidu.com/" if key == "baidu" else "https://www.so.com/"},
                                        timeout=max(1.2, one), max_bytes=2 * 1024 * 1024)
                    if resp.status != 200:
                        errors.append("%s：HTTP %s" % (name, resp.status))
                        continue
                    body = resp.text()
                if "安全验证" in body[:3000] or "验证码" in body[:3000] and len(body) < 30000:
                    errors.append("%s：要求验证码" % name)
                    continue
                found = parser(body)
                if not found:
                    errors.append("%s：页面里没有解析到结果" % name)
                    continue
                # 标题掉进“登录/下载APP”之类的不要；百度广告也滤掉
                found = [x for x in found if x["title"] and len(x["title"]) >= 3
                         and len(x["url"]) <= 600
                         and "baidu.php" not in x["url"]
                         and "不成功不收费" not in x["title"]]
                if not found:
                    errors.append("%s：结果为空" % name)
                    continue
                text = _format_results(qq, found, name)
                if qq != q:
                    text = "（原始查询带 site: 语法没有搜到，这是去掉 site: 后的结果）\n" + text
                _SEARCH_CACHE[ck] = text
                return text
            except Exception as e:
                dsh_http.debug_log("SEARCH engine %s failed: %s" % (name, str(e)[:200]))
                errors.append("%s：%s" % (name, str(e)[:120]))
                continue
    msg = ("搜索失败：「%s」没有拿到可用结果（%s）。可以换更具体的关键词，"
           "或直接 web_fetch 已知的官网地址。" % (q, "；".join(errors) if errors else "超时"))
    # 失败结果不缓存，换一次调用也许网络好了。
    return msg


# ---------------------------------------------------------------------------
# 网页抓取
# ---------------------------------------------------------------------------

def _is_private_url(url):
    try:
        u = urllib.parse.urlsplit(url)
        h = (u.hostname or "").lower().strip(".")
    except Exception:
        return True
    if u.scheme not in ("http", "https"):
        return True
    if h in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or h.endswith(".local"):
        return True
    try:
        import ipaddress
        ip = ipaddress.ip_address(h)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
    except ValueError:
        return False


def _pdf_text(body, limit=5000):
    """可选：装了 pypdf 就能读 PDF；没装就老实说读不了。"""
    try:
        import io
        try:
            from pypdf import PdfReader  # type: ignore
        except Exception:
            from PyPDF2 import PdfReader  # type: ignore
        reader = PdfReader(io.BytesIO(body))
        chunks = []
        n = 0
        for page in reader.pages[: 20]:
            txt = page.extract_text() or ""
            chunks.append(txt)
            n += len(txt)
            if n > limit:
                break
        return "\n".join(chunks).strip()
    except Exception as e:
        return None


def web_fetch(url, timeout=FETCH_TIMEOUT, max_chars=FETCH_MAX_CHARS):
    u = (url or "").strip().strip("<>")
    if not u:
        return "抓取失败：url 不能为空。"
    if len(u) > 3000:
        return "抓取失败：URL 太长（%d 字符）。" % len(u)
    if "://" not in u:
        u = "https://" + u
    allowed_private = os.environ.get("DSH_ALLOW_PRIVATE_FETCH") == "1"
    if _is_private_url(u) and not allowed_private:
        return "抓取失败：出于安全考虑，不抓取本机或内网地址（%s）。" % u[:120]
    if u in _FETCH_CACHE:
        return _FETCH_CACHE[u]
    started = time.time()
    budget = max(1.0, min(float(timeout or FETCH_TIMEOUT), FETCH_TIMEOUT))
    try:
        resp = dsh_http.get(
            u,
            headers={
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,"
                          "text/plain;q=0.8,*/*;q=0.5",
            },
            timeout=budget, max_bytes=1600000)
    except Exception as e:
        return "抓取失败：%s\n原因：%s\n可以换搜索结果里的其他链接试试。" % (
            u[:200], str(e)[:300])

    status = resp.status
    final_url = resp.url or u
    ct = (resp.content_type or "").lower()
    if status >= 400:
        extra = ""
        try:
            t = resp.text()
            if "<html" in t[:2000].lower() or "<!doctype" in t[:2000].lower():
                info = dsh_html.extract_page(t)
                extra = _clean_line(info.get("title") or info.get("text") or "")[:200]
            else:
                extra = _clean_line(t)[:200]
        except Exception:
            pass
        return "抓取失败：HTTP %d\nURL：%s\n%s" % (
            status, final_url[:300], ("页面提示：" + extra) if extra else
            "这个页面可能拒绝爬虫或需要登录，换一个来源看看。")

    if "pdf" in ct or resp.body[:5] == b"%PDF-":
        txt = _pdf_text(resp.body)
        if txt:
            out = "PDF 内容摘录：\n" + txt[:max_chars]
        else:
            out = ("这是一个 PDF 文件（%d 字节），当前环境没装 pypdf，暂时读不出文字。"
                   "可以换一个 HTML 来源核对。\nURL：%s" % (len(resp.body), final_url[:300]))
        _FETCH_CACHE[u] = out
        return out
    if ct.startswith("image/") or resp.body[:8].startswith(b"\x89PNG\r\n\x1a\n") or \
            resp.body[:3] == b"\xff\xd8\xff":
        return ("这是一个图片文件（%s，%d 字节），web_fetch 只抓文字，不解析图片内容。\nURL：%s"
                % (ct.split(";")[0] or "image", len(resp.body), final_url[:300]))

    is_html = ("html" in ct or "xml" in ct or
               b"<html" in resp.body[:2000].lower() or
               b"<!doctype html" in resp.body[:2000].lower())
    if is_html:
        html = resp.text()
        info = dsh_html.extract_page(html, base_url=final_url)
        title = _clean_line(info.get("title") or "")
        text = info.get("text") or ""
        # 一些反爬/登录页面正文很少，给模型一句明确的提示。
        low = (title + " " + text[:500]).lower()
        hint = ""
        if any(w in low for w in ("安全验证", "验证码", "访问验证", "just a moment",
                                  "access denied", "enable javascript", "请登录")):
            hint = "\n（页面像是验证/登录页，内容可能不完整。）"
        if not text:
            text = _clean_line(html)[:max_chars]
            hint += "\n（没有抽到干净正文，下面是页面文字。）"
        desc = _clean_line(info.get("description") or "")
        parts = ["标题：%s" % (title or "（无标题）"), "URL：%s" % final_url[:500]]
        if desc and desc not in text[: max(300, len(desc))]:
            parts.append("简介：%s" % desc[:400])
        parts.append("正文：\n" + text)
        out = "\n".join(parts) + hint
        if len(out) > max_chars + 800:
            out = out[: max_chars + 800].rstrip() + "\n…（页面太长，后面截断了）"
        links = info.get("links") or []
        if links:
            lines = ["", "页面内链接（需要继续核对时可以 web_fetch）："]
            for lk in links[:28]:
                lines.append("- %s\n  %s" % (_trim(lk["text"], 56), lk["url"][:300]))
            out += "\n".join(lines)
    else:
        text = resp.text()
        if "json" in ct:
            # 不改变 JSON 原样，只截断。模型自己会看。
            out = "JSON 内容：\n" + text[:max_chars]
        else:
            out = "文本内容：\n" + text[:max_chars]
        if not text.strip():
            out = "抓取成功，但页面内容是空的（%d 字节）。" % len(resp.body)
    if resp.truncated:
        out += "\n（响应太大，只读取了前面的部分。）"
    _FETCH_CACHE[u] = out
    return out


# ---------------------------------------------------------------------------
# calculate
# ---------------------------------------------------------------------------

_ALLOWED_BINOPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
}
_ALLOWED_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_ALLOWED_FUNCS = {
    "abs": abs, "round": round, "min": min, "max": max, "pow": pow,
    "sqrt": math.sqrt, "log": math.log, "log10": math.log10, "log2": math.log2,
    "exp": math.exp, "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "asin": math.asin, "acos": math.acos, "atan": math.atan,
    "floor": math.floor, "ceil": math.ceil, "fabs": math.fabs,
}
_ALLOWED_NAMES = {"pi": math.pi, "e": math.e, "tau": math.tau}


def calculate(expression):
    expr = (expression or "").strip().replace("×", "*").replace("÷", "/").replace("−", "-")
    if not expr:
        return "计算失败：表达式为空。"
    if len(expr) > 500:
        return "计算失败：表达式太长。"
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        return "计算失败：%s" % e

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.Name) and node.id in _ALLOWED_NAMES:
            return _ALLOWED_NAMES[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 1000:
                raise ValueError("指数太大")
            return _ALLOWED_BINOPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
            return _ALLOWED_UNARY[type(node.op)](ev(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _ALLOWED_FUNCS and not node.keywords:
            args = [ev(a) for a in node.args]
            return _ALLOWED_FUNCS[node.func.id](*args)
        if isinstance(node, (ast.Tuple, ast.List)):
            return [ev(x) for x in node.elts]
        raise ValueError("不支持的语法：%s" % type(node).__name__)

    try:
        value = ev(tree)
        if isinstance(value, float):
            if math.isnan(value) or math.isinf(value):
                return "计算失败：结果是 NaN/Inf。"
            if value.is_integer() and abs(value) < 1e15:
                value = int(value)
            else:
                value = round(value, 12)
        sval = str(value)
        if len(sval) > 500:
            sval = sval[:500] + "…"
        return "%s = %s" % (expr, sval)
    except Exception as e:
        return "计算失败：%s" % str(e)[:200]


# ---------------------------------------------------------------------------
# count_list
# ---------------------------------------------------------------------------

def count_list(items, pattern=None):
    if isinstance(items, str):
        items = [x for x in re.split(r"[\n,，、]+", items) if x.strip() != "" or True]
    if not isinstance(items, list):
        return "count_list 失败：items 需要是字符串数组。"
    vals = []
    for x in items[:3000]:
        if isinstance(x, (str, int, float)):
            vals.append(str(x))
        elif isinstance(x, dict):
            # 模型有时会传对象数组；取 title/name 字段，不然转成紧凑文字。
            vals.append(str(x.get("title") or x.get("name") or x)[:500])
        else:
            vals.append(str(x))
    total = len(vals)
    nonempty = sum(1 for x in vals if x.strip())
    lines = ["列表共 %d 项（非空 %d 项）。" % (total, nonempty)]
    if total > 3000:
        lines.append("（只统计了前 3000 项）")
    if pattern is not None and str(pattern) != "":
        p = str(pattern)
        hit = [x for x in vals if p in x]
        occ = sum(x.count(p) for x in vals)
        lines.append("包含「%s」的项：%d 项；共出现 %d 次。" % (p, len(hit), occ))
        for x in hit[:10]:
            lines.append("- " + _trim(x, 100))
        if len(hit) > 10:
            lines.append("…另外还有 %d 项" % (len(hit) - 10))
    else:
        from collections import Counter
        c = Counter(vals)
        if len(c) < total:
            lines.append("去重后 %d 种；出现次数最多的：" % len(c))
            for v, n in c.most_common(12):
                lines.append("- %s × %d" % (_trim(v, 80), n))
        else:
            lines.append("所有项都不重复。" if total else "列表是空的。")
    return "\n".join(lines)[:3000]


def run_tool(name, args, timeout=None, write_handler=None):
    """调度一个工具调用；任何异常都变成给模型的文字结果，不让循环崩掉。"""
    a = args if isinstance(args, dict) else {}
    try:
        if name == "web_search":
            return web_search(str(a.get("query", "")),
                              timeout=min(SEARCH_TIMEOUT, timeout or SEARCH_TIMEOUT))
        if name == "web_fetch":
            return web_fetch(str(a.get("url", "")),
                             timeout=min(FETCH_TIMEOUT, timeout or FETCH_TIMEOUT))
        if name == "calculate":
            return calculate(str(a.get("expression", "")))
        if name == "count_list":
            return count_list(a.get("items"), a.get("pattern"))
        if name == "crypto":
            return dsh_crypto.crypto_tool_result(
                str(a.get("text", "")), a.get("method", "auto"),
                str(a.get("key", "") or ""), a.get("shift"))
        if name == "skill":
            return dsh_skills.render_skill(str(a.get("name", "")))
        if name == "read_file":
            return dsh_skills.read_text_file(str(a.get("path", "")))
        if name == "run_python":
            return run_python(a.get("code", ""), timeout=_code_budget(a, timeout))
        if name == "run_code":
            return run_code(a.get("code", ""), str(a.get("language", "python")),
                            timeout=_code_budget(a, timeout))
        if name == "write_file":
            if write_handler is None:
                return "write_file 失败：当前上下文不能写文件。"
            return write_handler(a.get("path", ""), a.get("content", ""),
                                 a.get("description", ""))
        return "未知工具：%s。可用工具：web_search、web_fetch、calculate、count_list、write_file、crypto、skill、read_file、run_python、run_code。" % name
    except Exception as e:
        return "工具 %s 运行出错：%s: %s" % (name, type(e).__name__, str(e)[:250])


def _code_budget(args, outer_timeout):
    """Model-requested seconds, clipped to both 60s and the outer tool budget."""
    try:
        want = float(args.get("timeout") or 8)
    except Exception:
        want = 8.0
    try:
        outer = float(outer_timeout) if outer_timeout else 60.0
    except Exception:
        outer = 60.0
    return max(0.8, min(want, 60.0, max(0.8, outer - 0.2)))


# 给模型的工具说明。保持朴素，别写太长占 context。
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "搜一下网页。给几个关键词，返回几条真实的标题、链接和摘要。"
                           "配置了 Tavily 时优先使用 Tavily（带自动摘要），失败则自动回退百度/360。"
                           "新闻、人物、机构、价格、时间这些外面的事先搜它。"
                           "别用 site: 语法，直接写机构全称或网站名。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "要搜的词，尽量具体一点"}
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_fetch",
            "description": "打开一个网页，拿标题和正文。搜到结果以后用它点进去核对原文。",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "网页地址"}
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate",
            "description": "算个数学式，支持加减乘除、括号、乘方、sqrt/log/sin 这些。",
            "parameters": {
                "type": "object",
                "properties": {
                    "expression": {"type": "string", "description": "比如 (17+23)*2 或 sqrt(2)"}
                },
                "required": ["expression"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "count_list",
            "description": "数一个列表一共有几项、有没有重复，或者有几项包含某个词。",
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {"type": "array", "items": {"type": "string"}, "description": "要数的字符串列表"},
                    "pattern": {"type": "string", "description": "可选，数一下有几项包含这个词"}
                },
                "required": ["items"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "把文字写进当前目录的文件，子目录会自动建。题目要产物时用它，"
                           "path 用相对路径，比如 answer.txt。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对路径，比如 answer.txt 或 reports/result.md"},
                    "content": {"type": "string", "description": "要写进文件的完整内容"},
                    "description": {"type": "string", "description": "可选，一句话说明这个文件是什么"}
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "crypto",
            "description": "密码学/编码解码小工具。能解 base64、base32、hex、base58、url、morse、binary、"
                           "a1z26、bacon、polybius、caesar、rot13、atbash、affine、railfence、"
                           "vigenere、columnar、keyboard、xor、rc4、hill（给矩阵或已知明文短语）等；method=auto 会自动试常见层叠并按"
                           "像不像正常文字排行。不知道是什么就用 auto，再把密文原样贴给 text。",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "密文或编码串，别自己删掉 =、空格、换行"},
                    "method": {"type": "string", "description": "可选：auto（默认）或具体方法，如 base64、hex、caesar、morse、railfence、vigenere、xor、analyze"},
                    "key": {"type": "string", "description": "可选：密钥/位移/栅栏数，比如 vigenere 的 LEMON、railfence 的 3、rc4/xor 的 key"},
                    "shift": {"type": "integer", "description": "可选：凯撒密码的位移（返回解密结果时往回移）；Hill 的已知短语模式可用它指定块大小 n（如 4）"}
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "skill",
            "description": "Load the full instructions for a skill from this session's skill catalogue. "
                           "Call this before acting when the task names or clearly matches a skill. "
                           "Pass its exact kebab-case name.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Exact skill name from the available_skills list"}
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a text file from the current workspace or the dsh-lite project directory. "
                           "Use it for a skill's references/... file after loading that skill.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Absolute path, or a path relative to the current directory"}
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_python",
            "description": "在当前目录运行一小段 Python 代码，返回 stdout/stderr（默认 8 秒，可选 timeout 最多 60 秒）。"
                           "用于自定义密码算法、穷举、解析数据、复杂计算或验证中间结果；"
                           "可 import 项目里的 dsh_crypto。模型/网页/文件工具仍然优先用于查资料和读网页。",
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "完整可执行的 Python 代码，最后用 print 输出关键结果"},
                    "timeout": {"type": "integer", "description": "可选运行秒数，1-60，默认 8；做求解器/穷举可设 30-60"}
                },
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_code",
            "description": "用其他语言运行一小段代码，返回 stdout/stderr。language 可选："
                           "python、powershell、java、javascript、csharp、ruby、perl、php、go、rust、batch、vbscript；"
                           "本机没装的会提示可用列表。默认最多 8 秒（可选 timeout，上限 60）。"
                           "适合用不同语言写密码穷举、算法验证或数据处理。",
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "完整可执行的代码，最后把关键结果输出到 stdout"},
                    "language": {"type": "string", "description": "语言，默认 python；也可用 powershell、java、javascript、csharp 等"},
                    "timeout": {"type": "integer", "description": "可选运行秒数，1-60，默认 8"}
                },
                "required": ["code"],
            },
        },
    },
]
