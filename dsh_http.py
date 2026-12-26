# -*- coding: utf-8 -*-
"""dsh-lite 的网络小工具。

只用了 Python 标准库。两个地方我踩过坑，所以单独写清楚：
1. 跑分平台的 Runner 会通过环境变量注入带认证的代理和临时 CA；
   urllib 默认会读代理，但 Windows 上不一定会读 SSL_CERT_FILE，
   所以这里手动把环境里的 CA 文件都 load 一遍。
2. 按 19:47 的运行原则，Agent 不再用限时器截断外部网络请求。
   请求放进线程里，主线程只负责每隔几秒写一条心跳，等它自然结束；
   网络本身报错才返回失败，不会把“还在读图/读网页”的请求半路丢掉。
"""

import gzip
import http.cookiejar
import os
import queue
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

VERSION = "0.1.0"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 DSHLite/" + VERSION
)

# Remember hosts whose TLS certificate is expired/invalid. A new Runner treats
# such a failure as a hard task error, so later searches should not hand the
# model the same broken host again. The list is local runtime state, not secret.
_BAD_TLS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             ".dsh_bad_tls_hosts.txt")


def _load_bad_tls_hosts():
    try:
        with open(_BAD_TLS_FILE, "r", encoding="utf-8") as f:
            return set(x.strip().lower() for x in f if x.strip() and not x.startswith("#"))
    except Exception:
        return set()


_BAD_TLS_HOSTS = _load_bad_tls_hosts()


def _host_of(url):
    try:
        return (urllib.parse.urlsplit(url).hostname or "").lower()
    except Exception:
        return ""


def is_bad_tls_url(url):
    return _host_of(url) in _BAD_TLS_HOSTS


def _record_bad_tls(url):
    host = _host_of(url)
    if not host or host in _BAD_TLS_HOSTS:
        return
    _BAD_TLS_HOSTS.add(host)
    try:
        with open(_BAD_TLS_FILE, "a", encoding="utf-8") as f:
            f.write(host + "\n")
    except Exception:
        pass

# 同一个进程里的网页请求共用 cookie。360 和百度偶尔会先 302 设一个 cookie，
# 下一次请求再给结果；之前每次新建 opener 不带 cookie，就会一直卡在 302。
_COOKIE_JAR = http.cookiejar.CookieJar()


class HttpFailure(Exception):
    """网络层失败（超时、DNS、TLS 等）。不是 HTTP 4xx/5xx。"""


def debug_log(message):
    """可选的排查日志（只在设置了 DSH_DEBUG_LOG 时写文件）。

    Runner 不显示 Agent 的 stderr，所以排查 TLS/超时问题时可以把这行打开：
        set DSH_DEBUG_LOG=D:\\runner\\bench-debug.log
    只记方法、主机和结果，不记 Authorization。平时完全不写。
    """
    path = os.environ.get("DSH_DEBUG_LOG")
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write("%.3f %s\n" % (time.time(), str(message).replace("\n", " ")[:2000]))
    except Exception:
        pass


class Response(object):
    __slots__ = ("status", "url", "headers", "body", "truncated")

    def __init__(self, status, url, headers, body, truncated=False):
        self.status = status
        self.url = url
        self.headers = headers          # 普通 dict，key 小写
        self.body = body
        self.truncated = truncated

    @property
    def content_type(self):
        return self.headers.get("content-type", "")

    def text(self):
        return decode_text(self.body, self.content_type)


# ---------------------------------------------------------------------------
# CA 和代理
# ---------------------------------------------------------------------------

def make_ssl_context():
    """系统根证书 + 环境变量里的临时 CA 都信任。

    Runner 可能会把 SSL_CERT_FILE / REQUESTS_CA_BUNDLE / CURL_CA_BUNDLE /
    NODE_EXTRA_CA_CERTS 指向一张临时 CA 证书。Windows 的 Python 默认
    从系统证书库取根，不读 SSL_CERT_FILE，所以要手动 load。
    """
    ctx = ssl.create_default_context()
    candidates = []
    for name in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE",
                 "NODE_EXTRA_CA_CERTS"):
        p = os.environ.get(name)
        if p:
            candidates.append(p)
    # 有 certifi 就顺手加一下（没装也不影响）。
    try:
        import certifi  # type: ignore
        candidates.append(certifi.where())
    except Exception:
        pass
    # Linux/macOS 上有些发行版在设置了 SSL_CERT_FILE 后就不加载系统 bundle 了。
    for p in ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt",
              "/etc/ssl/cert.pem", "/usr/local/etc/openssl/cert.pem"):
        if os.path.exists(p):
            candidates.append(p)
    seen = set()
    for p in candidates:
        try:
            if not p or p in seen or not os.path.isfile(p):
                continue
            seen.add(p)
            ctx.load_verify_locations(cafile=p)
        except Exception:
            # 一个证书文件坏了不应该把别的根证书也弄丢。
            continue
    return ctx


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """看看 302 的 Location，不自动跟过去（解析搜索跳转链接时用）。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _opener(no_redirect=False, use_proxy=True):
    handlers = [urllib.request.HTTPCookieProcessor(_COOKIE_JAR),
                urllib.request.HTTPSHandler(context=make_ssl_context())]
    if use_proxy:
        # getproxies 会读 HTTP_PROXY/HTTPS_PROXY/ALL_PROXY/NO_PROXY（Windows 也会读注册表）。
        handlers.append(urllib.request.ProxyHandler(urllib.request.getproxies()))
    if no_redirect:
        handlers.append(_NoRedirect())
    return urllib.request.build_opener(*handlers)


def proxy_summary():
    """给调试日志用的，只显示代理主机，不显示用户名密码。"""
    try:
        proxies = urllib.request.getproxies()
    except Exception:
        return "（读不到代理配置）"
    out = []
    for k in ("http", "https", "all"):
        v = proxies.get(k) or proxies.get(k + "_proxy")
        if v:
            try:
                u = urllib.parse.urlsplit(v if "://" in v else "http://" + v)
                out.append("%s://%s:%s" % (u.scheme or "http", u.hostname or "?", u.port or "?"))
            except Exception:
                out.append("（已设置）")
    return ", ".join(out) if out else "未设置（直连）"


# ---------------------------------------------------------------------------
# 正文解码 / 解压
# ---------------------------------------------------------------------------

def _charset_from_content_type(ct):
    m = re.search(r"charset\s*=\s*[\"']?([\w\-]+)", ct or "", re.I)
    return m.group(1).strip().lower() if m else None


def _fix_charset(name):
    if not name:
        return None
    n = name.lower().strip("\"' ")
    if n in ("gb2312", "gbk", "gb_2312", "gb_2312-80", "x-gbk"):
        return "gb18030"
    if n in ("utf8", "utf-8"):
        return "utf-8"
    return n


def decode_text(body, content_type=""):
    """尽量把网页字节变成字符串。先按声明，乱码再换 gb18030/utf-8。"""
    if not body:
        return ""
    charset = _fix_charset(_charset_from_content_type(content_type))
    # BOM
    if body.startswith(b"\xef\xbb\xbf"):
        return body[3:].decode("utf-8", "replace")
    if body[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return body.decode("utf-16")
        except Exception:
            pass
    # HTML 头部 <meta charset=...>
    head = body[:8192].decode("ascii", "ignore")
    m = re.search(r"<meta[^>]+charset\s*=\s*[\"']?\s*([\w\-]+)", head, re.I)
    meta_cs = _fix_charset(m.group(1)) if m else None
    orders = []
    for c in (charset, meta_cs, "utf-8", "gb18030"):
        if c and c not in orders:
            orders.append(c)
    for c in orders:
        try:
            text = body.decode(c)
            # “声明 utf-8 实际是 gbk”的情况很常见：出现大量替换符就继续换。
            if text.count("\ufffd") > max(3, len(text) // 1000):
                continue
            return text
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", "replace")


def _decompress(body, encoding):
    enc = (encoding or "").lower()
    if not body or not enc:
        return body
    try:
        if "gzip" in enc:
            return gzip.decompress(body)
        if "deflate" in enc:
            try:
                return zlib.decompress(body)
            except zlib.error:
                return zlib.decompress(body, -zlib.MAX_WBITS)
    except Exception:
        return body
    return body


# ---------------------------------------------------------------------------
# 单次请求
# ---------------------------------------------------------------------------

def request(method, url, headers=None, data=None, timeout=20.0,
            max_bytes=2 * 1024 * 1024, no_redirect=False, use_proxy=True):
    """发一次 HTTP 请求，返回 Response。

    4xx/5xx 也作为 Response 返回（方便模型调用时看到错误信息）。
    DNS/TLS/连接错误统一抛 HttpFailure，并带一句人话。
    `timeout` 只决定等待时打印心跳的间隔，不会中断在途请求。
    """
    heartbeat = max(2.0, min(30.0, float(timeout) if timeout else 20.0))
    hdrs = {"User-Agent": USER_AGENT,
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7"}
    if headers:
        hdrs.update(headers)
    if isinstance(url, bytes):
        url = url.decode("utf-8")
    url = url.strip()
    if url.startswith("<") and url.endswith(">"):
        url = url[1:-1].strip()
    # 已经 percent-encode 的 URL 没问题；含中文/空格的交给 urllib 处理。
    if re.search(r"[^\x00-\x7f]", url) or " " in url:
        parts = urllib.parse.urlsplit(url)
        url = urllib.parse.urlunsplit((
            parts.scheme, parts.netloc,
            urllib.parse.quote(parts.path, safe="/%:@!$&'()*+,;=~"),
            urllib.parse.quote(parts.query, safe="=&%/:?+,;@!$'()*~"),
            parts.fragment,
        ))
    if not re.match(r"^https?://", url, re.I):
        raise HttpFailure("只支持 http/https 链接：%s" % url[:80])
    if is_bad_tls_url(url):
        raise HttpFailure("目标网站 HTTPS 证书已过期或不可信，已跳过（请换其他来源）：%s"
                          % _host_of(url))
    try:
        _u = urllib.parse.urlsplit(url)
        _where = "%s://%s%s" % (_u.scheme, _u.netloc, _u.path[:140])
    except Exception:
        _where = url[:150]
    debug_log("HTTP start %s %s heartbeat=%.1fs（不设硬截断）" % (method, _where, heartbeat))

    q = queue.Queue(1)

    def worker():
        try:
            op = _opener(no_redirect=no_redirect, use_proxy=use_proxy)
            req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
            try:
                # No socket timeout and no abandoned worker: the runner judges
                # whether the external request completed; cutting it in flight
                # loses usage/settlement and makes the trace look truncated.
                resp = op.open(req, timeout=None)
            except urllib.error.HTTPError as e:
                # 对 4xx/5xx，urllib 用异常带出 response，读一小段正文就行。
                try:
                    b = e.read(262144)
                except Exception:
                    b = b""
                h = {k.lower(): v for k, v in dict(e.headers or {}).items()}
                q.put(("ok", Response(e.code, e.geturl() or url, h, b, False)))
                return
            except urllib.error.URLError as e:
                reason = getattr(e, "reason", e)
                rtxt = "%s: %s" % (type(reason).__name__, str(reason)[:300])
                if "CERTIFICATE_VERIFY_FAILED" in rtxt.upper() or "certificate verify failed" in rtxt:
                    _record_bad_tls(url)
                q.put(("err", "%s: %s" % (type(reason).__name__, str(reason)[:200])))
                return
            finally:
                pass
            chunks = []
            total = 0
            truncated = False
            while True:
                try:
                    chunk = resp.read(65536)
                except Exception as e:
                    if chunks:
                        # 已经拿到一部分，正文还能凑合用。
                        break
                    q.put(("err", "%s: %s" % (type(e).__name__, str(e)[:200])))
                    return
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
                if total > max_bytes:
                    truncated = True
                    break
            body = b"".join(chunks)
            h = {k.lower(): v for k, v in dict(resp.headers or {}).items()}
            body = _decompress(body, h.get("content-encoding", ""))
            if len(body) > max_bytes * 2:
                body = body[:max_bytes * 2]
                truncated = True
            status = getattr(resp, "status", None) or getattr(resp, "code", 0)
            q.put(("ok", Response(int(status or 0), resp.geturl() or url, h, body, truncated)))
        except Exception as e:  # 线程不能悄悄把异常吞了
            if "CERTIFICATE_VERIFY_FAILED" in str(e).upper() or "certificate verify failed" in str(e):
                _record_bad_tls(url)
            try:
                q.put(("err", "%s: %s" % (type(e).__name__, str(e)[:200])))
            except Exception:
                pass

    t = threading.Thread(target=worker, name="dsh-http", daemon=True)
    t.start()
    started = time.time()
    while True:
        try:
            kind, payload = q.get(timeout=heartbeat)
            break
        except queue.Empty:
            elapsed = time.time() - started
            msg = "HTTP WAIT %s %s %.0fs" % (method, _where, elapsed)
            debug_log(msg)
            try:
                if os.environ.get("DSH_QUIET") != "1":
                    sys.stderr.write("[dsh-lite] %s\n" % msg)
                    sys.stderr.flush()
            except Exception:
                pass
    if kind == "err":
        debug_log("HTTP ERROR %s %s -> %s" % (method, _where, payload[:200]))
        raise HttpFailure(payload)
    debug_log("HTTP OK %s %s -> %s (%d bytes)" % (method, _where, payload.status, len(payload.body)))
    if payload.status in (301, 302, 303, 307, 308):
        debug_log("HTTP redirect target: %s" % str(payload.headers.get("location", ""))[:160])
    return payload


def get(url, headers=None, timeout=15.0, max_bytes=2 * 1024 * 1024,
        no_redirect=False, use_proxy=True):
    return request("GET", url, headers=headers, timeout=timeout,
                   max_bytes=max_bytes, no_redirect=no_redirect,
                   use_proxy=use_proxy)


def curl_get(url, timeout=8.0, max_bytes=2 * 1024 * 1024):
    """用系统自带的 curl.exe 抓一次（给夸克搜索兜底）。

    本机 urllib(OpenSSL) 访问 quark.sm.cn 会一直挂着，但 curl 正常，
    所以这里只在搜索的夸克分支里用一下。curl 同样继承 HTTP(S)_PROXY、
    CURL_CA_BUNDLE 这些环境变量；找不到 curl 就不走这条路。
    """
    debug_log("CURL start %s" % url[:180])
    import shutil
    import subprocess
    exe = shutil.which("curl.exe") or shutil.which("curl")
    if not exe:
        raise HttpFailure("系统没有 curl，跳过")
    cmd = [exe, "-sS", "-L", "--compressed", "--max-time", str(max(1, int(timeout) - 1)),
           "-A", USER_AGENT, "-H", "Accept-Language: zh-CN,zh;q=0.9,en;q=0.7",
           "--max-filesize", str(max_bytes), url]
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW，别弹黑框
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=max(1.5, timeout + 1.0), **kw)
    except subprocess.TimeoutExpired:
        raise HttpFailure("curl 请求超时（%.1fs）" % timeout)
    body = p.stdout or b""
    if not body:
        err = (p.stderr or b"").decode("utf-8", "replace").strip().replace("\n", " ")
        debug_log("CURL ERROR rc=%s %s" % (p.returncode, err[:180]))
        raise HttpFailure("curl 失败（退出码 %s）：%s" % (p.returncode, err[:160]))
    debug_log("CURL OK %d bytes" % len(body))
    return Response(200, url, {"content-type": "text/html; charset=utf-8"}, body, False)


def post_json(url, payload, key, timeout=60.0, max_bytes=4 * 1024 * 1024):
    """POST /chat/completions。凭据只放进 Authorization 头，不写日志。"""
    import json
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json",
        "Authorization": "Bearer " + key,
    }
    return request("POST", url, headers=headers, data=data, timeout=timeout,
                   max_bytes=max_bytes, use_proxy=True)


def redact(text, key):
    """把临时 key 从任何准备输出/落盘的文字里去掉。"""
    if text is None:
        return text
    s = str(text)
    if key:
        s = s.replace(key, "[临时凭据已隐藏]")
        # 有时错误信息会把 Authorization 整个打出来
        s = re.sub(r"(?i)(authorization\s*[:=]\s*bearer\s+)\S+", r"\1[临时凭据已隐藏]", s)
    return s
