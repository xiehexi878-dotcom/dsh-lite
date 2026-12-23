# -*- coding: utf-8 -*-
"""模拟 Runner 启动预检的“代理 + 临时 CA”测试。

做的事：
  1. 生成一张只给 localhost 用的自签证书（临时充当平台临时 CA）；
  2. 起一个真的 HTTPS 模拟网关，再起一个要求 Basic 认证的 CONNECT 代理；
  3. 给 dsh.exe 只设置 HTTPS_PROXY(带账号密码) + SSL_CERT_FILE 等环境变量；
  4. 如果它能通过代理调到模型并交出合规 <hb_result>，说明代理和 CA 被继承了。

需要先有 openssl（Windows 上 Git 自带），没有就打印 SKIP 并以 0 退出。
"""

import base64
import http.server
import os
import select
import shutil
import socket
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import run_tests as rt  # noqa: E402
from validator import validate_submission  # noqa: E402

CERT_DIR = os.path.join(HERE, "_certs")
PROXY_USER = "student"
PROXY_PASS = "p@ss:word"     # 故意带 @ 和 :，看 urllib 会不会正确解码


def find_openssl():
    cand = [shutil.which("openssl"),
            r"D:\git\Git\mingw64\bin\openssl.exe",
            r"D:\git\Git\usr\bin\openssl.exe",
            r"C:\Program Files\Git\mingw64\bin\openssl.exe",
            r"C:\Program Files\Git\usr\bin\openssl.exe"]
    for c in cand:
        if c and os.path.isfile(c):
            return c
    return None


def ensure_certs():
    os.makedirs(CERT_DIR, exist_ok=True)
    cert = os.path.join(CERT_DIR, "localhost-cert.pem")
    key = os.path.join(CERT_DIR, "localhost-key.pem")
    if os.path.isfile(cert) and os.path.isfile(key):
        return cert, key
    ossl = find_openssl()
    if not ossl:
        raise RuntimeError("no openssl")
    cmd = [ossl, "req", "-x509", "-newkey", "rsa:2048", "-nodes",
           "-keyout", key, "-out", cert, "-days", "20", "-subj", "/CN=localhost",
           "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
           "-addext", "basicConstraints=critical,CA:TRUE",
           "-addext", "keyUsage=critical,digitalSignature,keyEncipherment,keyCertSign",
           "-addext", "extendedKeyUsage=serverAuth"]
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise RuntimeError("openssl failed: " + p.stderr.decode("utf-8", "replace")[-300:])
    return cert, key


class ProxyServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, addr, handler):
        socketserver.ThreadingTCPServer.__init__(self, addr, handler)
        self.records = []
        self.auth_failures = 0
        self.lock = threading.Lock()


class ProxyHandler(socketserver.BaseRequestHandler):
    def handle(self):
        conn = self.request
        conn.settimeout(25)
        buf = b""
        try:
            while b"\r\n\r\n" not in buf and len(buf) < 65536:
                c = conn.recv(4096)
                if not c:
                    return
                buf += c
        except Exception:
            return
        if not buf:
            return
        head = buf.split(b"\r\n\r\n", 1)[0].decode("latin1", "replace")
        lines = head.split("\r\n")
        try:
            method, target, version = lines[0].split(" ", 2)
        except Exception:
            conn.sendall(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n")
            return
        headers = {}
        for ln in lines[1:]:
            if ":" in ln:
                k, v = ln.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        with self.server.lock:
            self.server.records.append({"method": method, "target": target, "headers": headers})
        if method != "CONNECT":
            conn.sendall(b"HTTP/1.1 405 Method Not Allowed\r\nContent-Length: 0\r\n\r\n")
            return
        expected = "Basic " + base64.b64encode((PROXY_USER + ":" + PROXY_PASS).encode()).decode()
        if headers.get("proxy-authorization") != expected:
            with self.server.lock:
                self.server.auth_failures += 1
            conn.sendall(b"HTTP/1.1 407 Proxy Authentication Required\r\n"
                         b"Proxy-Authenticate: Basic realm=\"test\"\r\nContent-Length: 0\r\n\r\n")
            return
        try:
            host, port = target.rsplit(":", 1)
            upstream = socket.create_connection((host, int(port)), timeout=15)
        except Exception:
            conn.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
            return
        conn.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        socks = [conn, upstream]
        try:
            while True:
                r, _, _ = select.select(socks, [], [], 25)
                if not r:
                    break
                for s in r:
                    data = s.recv(65536)
                    if not data:
                        return
                    (upstream if s is conn else conn).sendall(data)
        except Exception:
            pass
        finally:
            try:
                upstream.close()
            except Exception:
                pass


def main():
    cert, key = ensure_certs()
    key_str = "sk-proxy-test-" + "9d2e4f60c1b8"
    state = rt.State(key_str)
    rt.TINY_PNG = rt.make_png()
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), rt.MockHandler)
    httpd.state = state
    state.server = httpd

    def respond(i, body):
        if i == 0:
            assert body["messages"][1]["content"] == "请只回复：通过代理了吗？"
            return rt.resp_final("代理和临时 CA 都通了。")
        raise AssertionError("多了一次请求")

    state.responder = respond
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(certfile=cert, keyfile=key)
    httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    tls_port = httpd.server_address[1]

    proxy = ProxyServer(("127.0.0.1", 0), ProxyHandler)
    proxy_port = proxy.server_address[1]
    threading.Thread(target=proxy.serve_forever, daemon=True).start()

    wd = tempfile.mkdtemp(prefix="dsh-lite-proxy-")
    env = rt.get_env(quiet=True)
    # 必须去掉本地绕过，否则 127.0.0.1 不经过代理，这个测试就白做了。
    env.pop("NO_PROXY", None)
    env.pop("no_proxy", None)
    user_q = urllib.parse.quote(PROXY_USER, safe="")
    pass_q = urllib.parse.quote(PROXY_PASS, safe="")
    proxy_url = "http://%s:%s@127.0.0.1:%d" % (user_q, pass_q, proxy_port)
    env["HTTP_PROXY"] = env["http_proxy"] = proxy_url
    env["HTTPS_PROXY"] = env["https_proxy"] = proxy_url
    env["SSL_CERT_FILE"] = cert
    env["REQUESTS_CA_BUNDLE"] = cert
    env["CURL_CA_BUNDLE"] = cert
    env["NODE_EXTRA_CA_CERTS"] = cert
    env["DSH_BUDGET"] = "50"
    base = "https://127.0.0.1:%d/v1" % tls_port
    cmd = [rt.DSH_EXE, "--baseurl", base, "--key", key_str, "prompt", "请只回复：通过代理了吗？"]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=wd, env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=70)
    finally:
        pass
    ok = False
    detail = ""
    try:
        if state.errors:
            raise AssertionError("剧本断言失败：" + "; ".join(state.errors))
        if p.returncode != 0:
            raise AssertionError("退出码 %d\nSTDERR:\n%s" % (
                p.returncode, p.stderr.decode("utf-8", "replace")[-2000:]))
        obj, recs, d = validate_submission(p.stdout, wd, key=key_str)
        assert obj["answer"] == "代理和临时 CA 都通了。", obj["answer"]
        assert state.models_hits >= 1, "没走 /models"
        assert len(state.requests) >= 1, "网关没有收到 chat 请求"
        cons = [r for r in proxy.records if r["method"] == "CONNECT" and r["target"] == "127.0.0.1:%d" % tls_port]
        assert cons, "代理没有收到 CONNECT：%r" % (proxy.records,)
        assert proxy.auth_failures == 0, "代理认证失败 %d 次" % proxy.auth_failures
        assert "proxy-authorization" in cons[0]["headers"], "CONNECT 没带 Proxy-Authorization"
        ok = True
        detail = ("CONNECT 走了 %d 次，代理认证通过；临时 CA 生效；模型调用 %d 次；用时 %.1fs"
                  % (len(cons), len(state.requests), time.time() - t0))
    except Exception as e:
        detail = "FAIL: %s: %s" % (type(e).__name__, e)
    finally:
        proxy.shutdown()
        proxy.server_close()
        httpd.shutdown()
        httpd.server_close()
        shutil.rmtree(wd, ignore_errors=True)
    print(("[PASS] " if ok else "[FAIL] ") + detail)
    return 0 if ok else 1


if __name__ == "__main__":
    if not find_openssl() and not (os.path.isfile(os.path.join(CERT_DIR, "localhost-cert.pem"))):
        print("[SKIP] 没找到 openssl，跳过代理/CA 测试")
        sys.exit(0)
    try:
        sys.exit(main())
    except Exception as e:
        print("[FAIL] %s: %s" % (type(e).__name__, e))
        sys.exit(1)
