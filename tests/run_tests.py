# -*- coding: utf-8 -*-
"""dsh-lite 的本地“模拟跑分”测试。

起一个本地小网关（假装是平台的 /chat/completions），按剧本让模型要工具，
再用 validator.py 按老师文档的严格规则检查 stdout / outputs / trace。
用法：
    python tests/run_tests.py            # 含一次真实联网搜索
    python tests/run_tests.py --offline  # 只跑不依赖外网的
"""

import argparse
import http.server
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from validator import validate_submission, ValidationError  # noqa: E402

DSH_EXE = os.path.join(ROOT, "dsh.exe")
DSH_PY = os.path.join(ROOT, "dsh_lite.py")
TEST_KEY = "sk-class-test-7f3a9c2e8b1d4f60"     # 故意放的假 key，用来检查会不会漏出去
TINY_PNG = None


def make_png(w=12, h=12):
    rows = []
    for y in range(h):
        row = bytearray([0])
        for x in range(w):
            row += bytes(((x * 20 + 40) % 256, (y * 20 + 80) % 256, 190))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw))
    png += chunk(b"IEND", b"")
    return png


PAGE_HTML = """<!doctype html><html><head><meta charset="utf-8">
<title>测试项目页</title></head><body>
<header class="site-header"><nav><a href="/home">首页</a><a href="/about">关于</a></nav></header>
<article><h1>测试项目页</h1>
<p>本项目代号为 BLUE-FINCH-427。</p>
<p>这个页面是 dsh-lite 测试用的，发布日期是 2026-12-23。</p>
<p>补充说明：项目负责人是测试机器人；本页只用于核对 web_fetch 是否能抽取正文。</p>
</article>
<footer>版权所有</footer></body></html>"""


# ---------------------------------------------------------------------------
# 模拟网关
# ---------------------------------------------------------------------------

class State(object):
    def __init__(self, key):
        self.key = key
        self.requests = []          # 每次 POST /chat/completions 的记录
        self.responder = None
        self.errors = []
        self.models_hits = 0
        self.page_hits = []


class MockHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, body, ctype="application/json; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def do_GET(self):
        st = self.server.state
        path = urllib.parse.urlsplit(self.path).path
        if path == "/v1/models":
            st.models_hits += 1
            body = json.dumps({"object": "list", "data": [
                {"id": "mock-embedding", "object": "model"},
                {"id": "mock-chat", "object": "model"},
            ]}).encode("utf-8")
            self._send(200, body)
            return
        if path == "/files/invoice.png":
            st.page_hits.append(path)
            self._send(200, TINY_PNG, "image/png")
            return
        if path == "/files/items.csv":
            st.page_hits.append(path)
            data = "编号,名称\n1,ALPHA-7\n2,BETA-8\n3,GAMMA-9\n".encode("utf-8")
            self._send(200, data, "text/csv; charset=utf-8")
            return
        if path == "/page":
            st.page_hits.append(path)
            self._send(200, PAGE_HTML.encode("utf-8"), "text/html; charset=utf-8")
            return
        if path == "/missing":
            self._send(404, "<html><head><title>找不到页面</title></head><body><p>Not here</p></body></html>".encode("utf-8"), "text/html; charset=utf-8")
            return
        self._send(404, b"not found", "text/plain; charset=utf-8")

    def do_POST(self):
        st = self.server.state
        path = urllib.parse.urlsplit(self.path).path
        if path != "/v1/chat/completions":
            self._send(404, b'{"error":{"message":"unknown path"}}')
            return
        try:
            n = int(self.headers.get("Content-Length", "0") or "0")
            raw = self.rfile.read(n)
            body = json.loads(raw.decode("utf-8"))
        except Exception as e:
            self._send(400, json.dumps({"error": {"message": "bad body: %s" % e}}).encode("utf-8"))
            return
        st.requests.append({
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "body": body,
            "raw": raw,
        })
        if self.headers.get("Authorization") != "Bearer " + st.key:
            self._send(401, json.dumps({"error": {"message": "invalid key"}}).encode("utf-8"))
            return
        if body.get("stream") is not False:
            st.errors.append("请求里 stream 不是 false")
        if st.responder is None:
            self._send(500, json.dumps({"error": {"message": "no responder"}}).encode("utf-8"))
            return
        try:
            status, obj = st.responder(len(st.requests) - 1, body)
        except AssertionError as e:
            st.errors.append("第 %d 次请求的剧本断言失败：%s" % (len(st.requests), e))
            self._send(500, json.dumps({"error": {"message": "MOCK ASSERT: %s" % e}}, ensure_ascii=False).encode("utf-8"))
            return
        except Exception as e:
            st.errors.append("responder 异常：%r" % (e,))
            self._send(500, json.dumps({"error": {"message": "mock error: %s" % e}}, ensure_ascii=False).encode("utf-8"))
            return
        self._send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"))


def start_server(state):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
    srv.state = state
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv


# ---------------------------------------------------------------------------
# 剧本小工具
# ---------------------------------------------------------------------------

def tc(cid, name, args=None, raw=None):
    if raw is None:
        raw = json.dumps({} if args is None else args, ensure_ascii=False)
    return {"id": cid, "type": "function",
            "function": {"name": name, "arguments": raw}}


def resp_tool(calls, content="", reasoning=None):
    msg = {"role": "assistant", "content": content, "tool_calls": calls}
    if reasoning is not None:
        msg["reasoning_content"] = reasoning
    return 200, {
        "id": "chatcmpl-mock", "object": "chat.completion", "created": 1797990000,
        "model": "mock-chat",
        "choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls"}],
    }


def resp_final(text):
    return 200, {
        "id": "chatcmpl-mock", "object": "chat.completion", "created": 1797990001,
        "model": "mock-chat",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                     "finish_reason": "stop"}],
    }


def resp_content(text):
    """只有正文、没有标准 tool_calls 的回复（模拟 DSML 文本的情况）。"""
    return 200, {
        "id": "chatcmpl-mock", "object": "chat.completion", "created": 1797990002,
        "model": "mock-chat",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                     "finish_reason": "stop"}],
    }


def resp_error(status, message):
    return status, {"error": {"message": message, "type": "mock_error"}}


def tool_messages(body):
    return [m for m in body.get("messages", []) if m.get("role") == "tool"]


def tool_names(body):
    return [t.get("function", {}).get("name") for t in (body.get("tools") or [])]


def check_tools(body):
    names = tool_names(body)
    assert names == ["web_search", "web_fetch", "calculate", "count_list", "write_file", "crypto", "skill", "read_file", "run_python", "run_code"], "工具列表不对：%r" % names


def get_env(quiet=True):
    env = os.environ.copy()
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        env.pop(k, None)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"
    env["DSH_ALLOW_PRIVATE_FETCH"] = "1"
    env["DSH_BUDGET"] = "70"
    env["DSH_QUIET"] = "1" if quiet else "0"
    env.pop("DSH_MODEL", None)
    env.pop("DSH_DEBUG", None)
    return env


def run_agent(state, prompt, responder, quiet=True, expect_ok=True, extra_env=None, timeout=80):
    state.requests = []
    state.errors = []
    state.responder = responder
    wd = tempfile.mkdtemp(prefix="dsh-lite-test-")
    env = get_env(quiet=quiet)
    if extra_env:
        env.update(extra_env)
    base = "http://127.0.0.1:%d/v1" % state.server.server_address[1]
    cmd = [DSH_EXE, "--baseurl", base, "--key", state.key, "prompt", prompt] if os.path.exists(DSH_EXE) else \
          [sys.executable, DSH_PY, "--baseurl", base, "--key", state.key, "prompt", prompt]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=wd, env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=timeout)
    except subprocess.TimeoutExpired:
        shutil.rmtree(wd, ignore_errors=True)
        raise AssertionError("dsh 运行超时（%ss）" % timeout)
    took = time.time() - t0
    stdout, stderr = p.stdout, p.stderr
    info = {"stdout": stdout, "stderr": stderr, "rc": p.returncode, "seconds": took, "cwd": wd}
    if state.errors:
        raise AssertionError("剧本断言失败：\n" + "\n".join(state.errors) + "\nSTDERR:\n" +
                             stderr.decode("utf-8", "replace")[-2500:])
    if expect_ok:
        if p.returncode != 0:
            raise AssertionError("dsh 退出码 %d（期望 0）\nSTDERR:\n%s\nSTDOUT:\n%s" % (
                p.returncode, stderr.decode("utf-8", "replace")[-2500:],
                stdout.decode("utf-8", "replace")[:1500]))
        try:
            obj, recs, details = validate_submission(stdout, wd, key=state.key)
        except ValidationError as e:
            raise AssertionError("提交校验失败：%s\nSTDOUT前2000字:\n%s\nSTDERR:\n%s" % (
                e, stdout.decode("utf-8", "replace")[:2000], stderr.decode("utf-8", "replace")[-1500:]))
        info.update(obj=obj, recs=recs, details=details)
    else:
        info["stderr_text"] = stderr.decode("utf-8", "replace")
        info["stdout_text"] = stdout.decode("utf-8", "replace")
    return info


def snapshot_outputs(wd, obj):
    data = {}
    for o in obj["outputs"]:
        path = os.path.join(wd, o["path"].replace("/", os.sep))
        data[o["path"]] = open(path, "rb").read()
    return data


# ---------------------------------------------------------------------------
# 各个测试
# ---------------------------------------------------------------------------

def test_simple_write_file(state, server):
    prompt = "求 19 与 23 的和，并把结果写入 answer.txt。"
    port = server.server_address[1]

    def respond(i, body):
        if i == 0:
            check_tools(body)
            assert body["model"] == "mock-chat", "模型没有从 /models 里选，而是 %r" % body.get("model")
            assert body["messages"][1]["content"] == prompt, "prompt 被改了"
            assert body["messages"][0]["role"] == "system"
            return resp_tool([tc("call_write_1", "write_file", {
                "path": "answer.txt", "content": "42", "description": "19 与 23 的求和结果"})],
                reasoning="要求写文件，先调用 write_file。")
        calls = [m for m in body["messages"] if m.get("role") == "assistant" and m.get("tool_calls")]
        assert calls, "历史里没有 assistant 的 tool_calls"
        assert calls[-1].get("reasoning_content") == "要求写文件，先调用 write_file。", "reasoning_content 没带回"
        tms = tool_messages(body)
        assert len(tms) == 1 and tms[0]["tool_call_id"] == "call_write_1"
        assert "已写入 answer.txt" in tms[0]["content"]
        return resp_final("42")

    r = run_agent(state, prompt, respond)
    assert r["obj"]["answer"] == "42", r["obj"]["answer"]
    assert r["obj"]["outputs"] == [{"path": "answer.txt", "content": "19 与 23 的求和结果"}]
    data = snapshot_outputs(r["cwd"], r["obj"])
    assert data["answer.txt"].decode("utf-8") == "42"
    roles = [x["role"] for x in r["recs"]]
    assert roles == ["system", "user", "assistant", "tool", "assistant"], roles
    assert r["recs"][0]["turn"] == 0 and r["recs"][1]["turn"] == 1
    assert r["recs"][2]["content"] == ""
    assert r["recs"][3]["name"] == "write_file"
    assert r["recs"][3]["arguments"]["path"] == "answer.txt"
    assert r["recs"][3]["end_time"] >= r["recs"][3]["time"]
    assert r["recs"][-1]["content"] == "42"
    assert TEST_KEY not in r["stdout"].decode("utf-8")
    assert TEST_KEY.encode() not in open(r["obj"]["trace"], "rb").read()
    shutil.rmtree(r["cwd"], ignore_errors=True)
    return "5 条记录，输出 answer.txt，reasoning_content 已回传"


def test_multi_tool_and_calculate(state, server):
    prompt = "请计算 (17+25)*2，并把计算过程和最终结果写入 sub/calc.txt。"
    port = server.server_address[1]

    def respond(i, body):
        if i == 0:
            check_tools(body)
            return resp_tool([
                tc("call_calc_1", "calculate", {"expression": "(17+25)*2"}),
                tc("call_write_2", "write_file", {
                    "path": "sub/calc.txt",
                    "content": "(17+25)*2 = 84\n最终结果：84\n",
                    "description": "先算括号，再乘 2，结果 84"}),
            ])
        tms = tool_messages(body)
        assert len(tms) == 2, "两个工具调用应该对应两个 tool 消息，实际 %d" % len(tms)
        assert [m["tool_call_id"] for m in tms] == ["call_calc_1", "call_write_2"]
        assert "(17+25)*2 = 84" in tms[0]["content"], tms[0]["content"]
        assert "已写入 sub/calc.txt" in tms[1]["content"]
        return resp_final("(17+25)*2 = 84")

    r = run_agent(state, prompt, respond)
    assert r["obj"]["answer"] == "(17+25)*2 = 84"
    assert r["obj"]["outputs"] == [{"path": "sub/calc.txt", "content": "先算括号，再乘 2，结果 84"}]
    data = snapshot_outputs(r["cwd"], r["obj"])
    assert data["sub/calc.txt"].decode("utf-8") == "(17+25)*2 = 84\n最终结果：84\n"
    roles = [x["role"] for x in r["recs"]]
    assert roles == ["system", "user", "assistant", "tool", "tool", "assistant"], roles
    assert r["recs"][2]["content"] == ""
    shutil.rmtree(r["cwd"], ignore_errors=True)
    return "一次返回两个 tool_calls，两个结果都回给了模型"


def test_web_fetch_local_pipeline(state, server):
    port = server.server_address[1]
    url = "http://127.0.0.1:%d/page" % port
    prompt = "请打开测试页面，告诉我页面里写着的项目代号是什么。"

    def respond(i, body):
        if i == 0:
            check_tools(body)
            return resp_tool([tc("call_fetch_1", "web_fetch", {"url": url})])
        tms = tool_messages(body)
        assert len(tms) == 1
        assert "BLUE-FINCH-427" in tms[0]["content"], "web_fetch 没抽到正文：" + tms[0]["content"][:500]
        assert "标题：测试项目页" in tms[0]["content"]
        assert "首页" not in tms[0]["content"].split("正文：", 1)[-1][:200], "导航菜单没清掉"
        return resp_final("项目代号是 BLUE-FINCH-427（来自测试页面原文）。")

    r = run_agent(state, prompt, respond)
    assert "BLUE-FINCH-427" in r["obj"]["answer"]
    assert r["recs"][3]["name"] == "web_fetch"
    assert "BLUE-FINCH-427" in r["recs"][3]["result"]
    assert r["obj"]["trace"].replace("\\", "/").endswith(".jsonl")
    assert "/page" in state.page_hits
    shutil.rmtree(r["cwd"], ignore_errors=True)
    return "web_fetch 抽取了标题/正文，剔除了导航，轨迹里带了页面原文"


def test_multimodal_attachment(state, server):
    port = server.server_address[1]
    sig = "X-Amz-Signature=deadbeefcafe1234"
    img_url = "http://127.0.0.1:%d/files/invoice.png?X-Amz-Algorithm=AWS4-HMAC-SHA256&%s&Expires=9999999999" % (port, sig)
    csv_url = "http://127.0.0.1:%d/files/items.csv?X-Amz-Signature=feedface9876&Expires=9999999999" % port
    prompt = ("请结合附件回答：图片的用途是什么？清单里有多少条记录？\n"
              "![附件 1](%s)\n[附件 2](%s)" % (img_url, csv_url))

    def respond(i, body):
        if i == 0:
            check_tools(body)
            user = body["messages"][1]["content"]
            assert isinstance(user, list), "有图时 user content 应该是 parts 数组"
            assert user[0]["type"] == "text"
            assert "[附件 1]" in user[0]["text"] and "[附件 2]" in user[0]["text"], user[0]["text"]
            assert "X-Amz" not in json.dumps(user, ensure_ascii=False), "附件签名链接进了模型消息"
            imgs = [p for p in user if p.get("type") == "image_url"]
            assert len(imgs) == 1, "应该有 1 个 image_url，实际 %d" % len(imgs)
            assert imgs[0]["image_url"]["url"].startswith("data:image/png;base64,")
            text = "\n".join(p.get("text", "") for p in user if p.get("type") == "text")
            assert "ALPHA-7" in text and "GAMMA-9" in text, "CSV 文本没塞进上下文"
            assert "3" in text
            return resp_final("图片是一张测试色块图；清单共有 3 条记录（ALPHA-7、BETA-8、GAMMA-9）。")
        return resp_final("不该走到这里")

    r = run_agent(state, prompt, respond)
    trace_text = open(r["obj"]["trace"], "rb").read().decode("utf-8")
    assert "deadbeef" not in trace_text and "feedface" not in trace_text and "X-Amz" not in trace_text, "签名串漏进轨迹"
    assert "[附件 1]" in r["recs"][1]["content"] and "[附件 2]" in r["recs"][1]["content"]
    assert "http" not in r["recs"][1]["content"], r["recs"][1]["content"]
    shutil.rmtree(r["cwd"], ignore_errors=True)
    return "image_url(data URL) 已发送；CSV 文本进入上下文；轨迹 replaced 为 [附件 N]"


def test_tool_argument_error_and_404(state, server):
    port = server.server_address[1]
    url = "http://127.0.0.1:%d/missing" % port
    prompt = "请查一下这个不存在的页面，并且故意给我一个坏参数试试工具报错。"

    def respond(i, body):
        if i == 0:
            check_tools(body)
            return resp_tool([
                tc("call_badargs", "web_search", raw='{"query": '),
                tc("call_404", "web_fetch", {"url": url}),
            ])
        tms = tool_messages(body)
        assert len(tms) == 2
        assert "不是合法的 JSON" in tms[0]["content"], tms[0]["content"][:200]
        assert "抓取失败" in tms[1]["content"] and "404" in tms[1]["content"], tms[1]["content"][:300]
        return resp_final("两个工具都没有成功，无法确认页面内容。")

    r = run_agent(state, prompt, respond)
    assert "无法确认" in r["obj"]["answer"]
    tool_recs = [x for x in r["recs"] if x["role"] == "tool"]
    assert len(tool_recs) == 2
    assert isinstance(tool_recs[0]["arguments"], dict) and "_raw" in tool_recs[0]["arguments"]
    assert "不是合法的 JSON" in tool_recs[0]["result"]
    assert "抓取失败" in tool_recs[1]["result"]
    shutil.rmtree(r["cwd"], ignore_errors=True)
    return "坏 JSON 参数和 404 都变成可读的 tool 结果，再回给模型"


def test_unsupported_tools_fallback(state, server):
    prompt = "直接回答：19+23 等于多少？"

    def respond(i, body):
        if i == 0:
            assert body.get("tools"), "第一次应该带 tools"
            return resp_error(400, "tools is not supported by this mock gateway")
        assert not body.get("tools"), "tools 不支持后，重试不应该再带 tools"
        assert not body.get("tool_choice")
        return resp_final("42")

    r = run_agent(state, prompt, respond)
    assert r["obj"]["answer"] == "42"
    roles = [x["role"] for x in r["recs"]]
    assert roles == ["system", "user", "assistant"], roles
    assert len(state.requests) == 2
    shutil.rmtree(r["cwd"], ignore_errors=True)
    return "网关报 tools 不支持时自动退回无工具模式，仍吐出合规结果"


def test_gateway_500_fails_cleanly(state, server):
    def respond(i, body):
        return resp_error(500, "mock hard failure")

    r = run_agent(state, "说一句话", respond, quiet=False, expect_ok=False)
    assert r["rc"] != 0, "500 时应该非零退出"
    assert "<hb_result>" not in r["stdout_text"], "失败时不应该输出结果块"
    assert "HTTP 500" in r["stderr_text"], r["stderr_text"][-500:]
    assert TEST_KEY not in r["stderr_text"] and TEST_KEY not in r["stdout_text"]
    assert len(state.requests) == 3, "5xx 应该重试 3 次，实际 %d" % len(state.requests)
    shutil.rmtree(r["cwd"], ignore_errors=True)
    return "500 -> 重试 3 次 -> stderr 写原因，退出码 1，无结果标记"


def test_empty_then_final(state, server):
    prompt = "给我一个最终答案。"

    def respond(i, body):
        if i == 0:
            return resp_final("   ")
        if i == 1:
            last_user = body["messages"][-1]
            assert last_user["role"] == "user" and "最终答案" in last_user["content"]
            return resp_final("最终答案是 42。")
        raise AssertionError("不应该有第三次")

    r = run_agent(state, prompt, respond)
    assert r["obj"]["answer"] == "最终答案是 42。"
    roles = [x["role"] for x in r["recs"]]
    assert roles == ["system", "user", "assistant"], roles
    shutil.rmtree(r["cwd"], ignore_errors=True)
    return "空正文没有写进轨迹，提醒一次后拿到答案"


def test_force_final_drops_tools_with_instruction(state, server):
    """收尾要真正停掉工具（不带 tools），并追加明确的“直接作答”指令。"""
    prompt = "先算 6*7，再直接给答案。"

    def respond(i, body):
        if i == 0:
            check_tools(body)
            assert body.get("tool_choice") == "auto", body.get("tool_choice")
            return resp_tool([tc("call_calc", "calculate", {"expression": "6*7"})])
        if i == 1:
            assert not body.get("tools"), "收尾轮应该不带 tools，实际还有 %r" % tool_names(body)
            assert not body.get("tool_choice"), "没有 tools 时不该带 tool_choice"
            last = body["messages"][-1]
            assert last.get("role") == "user" and "最终回答" in last.get("content", ""), \
                "收尾轮缺少“停止搜索、直接作答”的指令: %r" % (last,)
            assert "工具已停用" in last.get("content", "")
            tms = tool_messages(body)
            assert len(tms) == 1 and "42" in tms[0]["content"]
            return resp_final("42")
        raise AssertionError("多了一次请求")

    r = run_agent(state, prompt, respond, extra_env={"DSH_MAX_ROUNDS": "2"})
    assert r["obj"]["answer"] == "42"
    roles = [x["role"] for x in r["recs"]]
    assert roles == ["system", "user", "assistant", "tool", "assistant"], roles
    shutil.rmtree(r["cwd"], ignore_errors=True)
    return "收尾轮不再带 tools，并追加中文“停止搜索直接作答”指令，模型返回正常正文"


DSML_CALC = (
    '<｜DSML｜ calls>\n<｜DSML｜ invoke name="calculate">\n'
    '<｜DSML｜ parameter name="expression" string="true">6*7</｜DSML｜ parameter>\n'
    '</｜DSML｜ invoke>\n</｜DSML｜ calls>'
)
DSML_WRITE = (
    '  <｜｜DSML｜｜ calls> <｜｜DSML｜｜ invoke name="write_file"> '
    '<｜｜DSML｜｜ parameter name="path" string="true">answer.txt</｜｜DSML｜｜ parameter> '
    '<｜｜DSML｜｜ parameter name="content" string="true">42</｜｜DSML｜｜ parameter> '
    '<｜｜DSML｜｜ parameter name="description" string="true">6*7 的结果</｜｜DSML｜｜ parameter> '
    '</｜｜DSML｜｜ invoke> </｜｜DSML｜｜ calls>'
)


def test_dsml_normal_phase_executes(state, server):
    """非收尾轮遇到 <｜DSML｜ calls> 文本：解析回工具调用、真的执行、把结果回给模型。"""
    prompt = "算 6*7，把结果写到 answer.txt。"

    def respond(i, body):
        if i == 0:
            check_tools(body)
            assert body.get("tool_choice") == "auto"
            return resp_content(DSML_CALC)
        if i == 1:
            check_tools(body)
            assert body.get("tool_choice") == "auto", "正常阶段不应被误判为收尾"
            tms = tool_messages(body)
            assert len(tms) == 1 and "42" in tms[0]["content"], "DSML 里的 calculate 没有真的执行"
            asst = [m for m in body["messages"] if m.get("role") == "assistant" and m.get("tool_calls")]
            assert asst and asst[-1]["tool_calls"][0]["function"]["name"] == "calculate"
            assert "DSML" not in json.dumps(asst[-1], ensure_ascii=False), "合成历史时把 DSML 文本带回了"
            return resp_content(DSML_WRITE)
        if i == 2:
            tms = tool_messages(body)
            assert len(tms) == 2 and tms[1]["tool_call_id"]
            assert "已写入 answer.txt" in tms[1]["content"]
            return resp_final("42")
        raise AssertionError("多了一次请求")

    r = run_agent(state, prompt, respond)
    assert r["obj"]["answer"] == "42"
    data = snapshot_outputs(r["cwd"], r["obj"])
    assert data["answer.txt"].decode("utf-8") == "42"
    assert r["obj"]["outputs"] == [{"path": "answer.txt", "content": "6*7 的结果"}]
    roles = [x["role"] for x in r["recs"]]
    assert roles == ["system", "user", "assistant", "tool", "assistant", "tool", "assistant"], roles
    tool_recs = [x for x in r["recs"] if x["role"] == "tool"]
    assert [x["name"] for x in tool_recs] == ["calculate", "write_file"]
    for m in r["recs"]:
        if m["role"] != "system":
            assert "DSML" not in json.dumps(m, ensure_ascii=False), \
                "DSML 工具调用文本被当成答案/结果写进了轨迹"
    shutil.rmtree(r["cwd"], ignore_errors=True)
    return "正常阶段把单/双竖线 DSML 文本解析回 tool_call 并真的执行"


def test_forced_final_ignores_dsml(state, server):
    """收尾阶段模型仍吐 DSML：不再执行它，也不当答案；追加催促直到拿到正常正文。"""
    prompt = "请直接回答：6*7 等于几？"

    def respond(i, body):
        if i == 0:
            assert not body.get("tools"), "DSH_MAX_ROUNDS=1 时第一轮就应进入无工具收尾"
            assert "最终回答" in body["messages"][-1].get("content", "")
            return resp_content(DSML_CALC)
        if i == 1:
            assert not body.get("tools")
            assert len(tool_messages(body)) == 0, "收尾阶段不应执行 DSML 里的 calculate"
            assert body["messages"][-1].get("role") == "user"
            assert "不要调用工具" in body["messages"][-1].get("content", "")
            return resp_final("42")
        raise AssertionError("多了一次请求")

    r = run_agent(state, prompt, respond, extra_env={"DSH_MAX_ROUNDS": "1"})
    assert r["obj"]["answer"] == "42"
    roles = [x["role"] for x in r["recs"]]
    assert roles == ["system", "user", "assistant"], roles
    for m in r["recs"]:
        if m["role"] != "system":
            assert "DSML" not in json.dumps(m, ensure_ascii=False)
    shutil.rmtree(r["cwd"], ignore_errors=True)
    return "收尾阶段忽略 DSML、不执行、不提交；再催一次后拿到正常“42”"


def test_forced_final_cancels_standard_tool_calls(state, server):
    """收尾阶段若模型返回标准 tool_calls，也要回“取消”的 tool 消息闭合，不能留悬空调用。"""
    prompt = "请直接回答：6*7 等于几？"

    def respond(i, body):
        if i == 0:
            assert not body.get("tools")
            return resp_tool([tc("late_write", "write_file",
                                 {"path": "answer.txt", "content": "42", "description": "x"})])
        if i == 1:
            assert not body.get("tools")
            tms = tool_messages(body)
            assert len(tms) == 1 and "取消" in tms[0]["content"], tms
            return resp_final("42")
        raise AssertionError("多了一次请求")

    r = run_agent(state, prompt, respond, extra_env={"DSH_MAX_ROUNDS": "1"})
    assert r["obj"]["answer"] == "42"
    assert r["obj"]["outputs"] == [], "收尾阶段被取消的 write_file 不应真的写文件"
    roles = [x["role"] for x in r["recs"]]
    assert roles == ["system", "user", "assistant", "tool", "assistant"], roles
    tool_rec = [x for x in r["recs"] if x["role"] == "tool"][0]
    assert tool_rec["name"] == "write_file" and "取消" in tool_rec["result"]
    shutil.rmtree(r["cwd"], ignore_errors=True)
    return "收尾阶段标准 tool_calls 也被闭合为“已取消”，无悬空调用、不产生副作用"


def test_prompt_exact_and_unicode(state, server):
    prompt = "第一行有 \"双引号\" 和 '单引号'\n第二行：C:\\tmp\\a b\\ 以及 100% 和 emoji 😺\n第三行\t有制表符 和 结尾两个空格  "

    def respond(i, body):
        got = body["messages"][1]["content"]
        assert got == prompt, "prompt 没有原样到达：\n%r\n%r" % (got, prompt)
        return resp_final("收到。")

    r = run_agent(state, prompt, respond)
    assert r["recs"][1]["content"] == prompt
    shutil.rmtree(r["cwd"], ignore_errors=True)
    return "dsh.exe 传递引号/反斜杠/换行/emoji/尾随空格，prompt 原样保留"


def test_real_web_search_flow(state, server):
    prompt = "请先搜索华南理工大学计算机科学与工程学院官网，打开官网后告诉我官网地址。"

    def respond(i, body):
        if i == 0:
            return resp_tool([tc("call_search_1", "web_search", {"query": "华南理工大学计算机科学与工程学院 官网"})])
        tms = tool_messages(body)
        assert tms, "缺少 tool 消息"
        search_result = tms[0]["content"]
        assert "搜索：" in search_result and "搜索失败" not in search_result, "真实 web_search 没拿到结果：" + search_result[:300]
        assert "华南理工大学" in search_result
        return resp_tool([tc("call_fetch_2", "web_fetch", {"url": "https://www2.scut.edu.cn/cs/"})])
        # 下一个请求会带着第二个 tool 结果回来……但 respond 只能在 i==1 返回；所以用 i==2 分支处理。

    # 包一层：i==2 时先验证 fetch 结果再回答
    def respond2(i, body):
        if i == 0:
            return resp_tool([tc("call_search_1", "web_search", {"query": "华南理工大学计算机科学与工程学院 官网"})])
        if i == 1:
            tms = tool_messages(body)
            assert len(tms) == 1 and "搜索：" in tms[0]["content"] and "搜索失败" not in tms[0]["content"], \
                "真实 web_search 没拿到结果：" + tms[0]["content"][:300]
            assert "华南理工大学" in tms[0]["content"]
            return resp_tool([tc("call_fetch_2", "web_fetch", {"url": "https://www2.scut.edu.cn/cs/"})])
        if i == 2:
            tms = tool_messages(body)
            assert len(tms) == 2
            fr = tms[1]["content"]
            assert "标题：计算机学院" in fr or "计算机科学与工程学院" in fr, "web_fetch 没抽到内容：" + fr[:300]
            assert "抓取失败" not in fr[:50], fr[:300]
            assert len(fr) > 500
            return resp_final("官网地址是 https://www2.scut.edu.cn/cs/ 。页面标题为“计算机学院”。")
        raise AssertionError("多了一次请求")

    r = run_agent(state, prompt, respond2, timeout=110)
    assert "www2.scut.edu.cn/cs" in r["obj"]["answer"]
    tool_recs = [x for x in r["recs"] if x["role"] == "tool"]
    assert [x["name"] for x in tool_recs] == ["web_search", "web_fetch"]
    assert "搜索：" in tool_recs[0]["result"] and "网页" not in tool_recs[0]["result"][:20]
    assert "正文：" in tool_recs[1]["result"]
    shutil.rmtree(r["cwd"], ignore_errors=True)
    return "真实联网 web_search -> 真实官网 web_fetch -> 最终答案；两个 tool 都有结果，没有“未收到工具结果”"


def test_usage_error(state, server):
    wd = tempfile.mkdtemp(prefix="dsh-lite-usage-")
    env = get_env(quiet=True)
    p = subprocess.run([DSH_EXE, "--baseurl", "http://127.0.0.1:1/v1", "--key", "secret-x", "prompt"],
                       cwd=wd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out = p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace")
    assert p.returncode == 2, "参数不够应退出 2，实际 %d" % p.returncode
    assert "<hb_result>" not in out
    assert "参数错误" in err and "secret-x" not in err and "secret-x" not in out
    shutil.rmtree(wd, ignore_errors=True)
    return "缺参数 -> 退出码 2 + 用法说明，且不打印 key"


def test_direct_python_entry(state, server):
    """不经过 dsh.exe，直接用 python dsh_lite.py 也应能跑（便于课堂演示）。"""
    prompt = "只回复：OK"

    def respond(i, body):
        if i == 0:
            return resp_final("OK")
        raise AssertionError("多了一次请求")

    state.requests = []
    state.errors = []
    state.responder = respond
    wd = tempfile.mkdtemp(prefix="dsh-lite-py-")
    env = get_env(quiet=True)
    base = "http://127.0.0.1:%d/v1" % state.server.server_address[1]
    p = subprocess.run([sys.executable, DSH_PY, "--baseurl", base, "--key", state.key, "prompt", prompt],
                       cwd=wd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")[-800:]
    obj, recs, _ = validate_submission(p.stdout, wd, key=state.key)
    assert obj["answer"] == "OK"
    shutil.rmtree(wd, ignore_errors=True)
    return "python dsh_lite.py ... 的备用入口也能通过校验"


# ---------------------------------------------------------------------------
# 主程序
# ---------------------------------------------------------------------------

ALL_TESTS = [
    ("simple_write_file", test_simple_write_file, False),
    ("multi_tool_and_calculate", test_multi_tool_and_calculate, False),
    ("web_fetch_local_pipeline", test_web_fetch_local_pipeline, False),
    ("multimodal_attachment", test_multimodal_attachment, False),
    ("tool_argument_error_and_404", test_tool_argument_error_and_404, False),
    ("unsupported_tools_fallback", test_unsupported_tools_fallback, False),
    ("gateway_500_fails_cleanly", test_gateway_500_fails_cleanly, False),
    ("empty_then_final", test_empty_then_final, False),
    ("force_final_drops_tools_with_instruction", test_force_final_drops_tools_with_instruction, False),
    ("dsml_normal_phase_executes", test_dsml_normal_phase_executes, False),
    ("forced_final_ignores_dsml", test_forced_final_ignores_dsml, False),
    ("forced_final_cancels_standard_tool_calls", test_forced_final_cancels_standard_tool_calls, False),
    ("prompt_exact_and_unicode", test_prompt_exact_and_unicode, False),
    ("real_web_search_flow", test_real_web_search_flow, True),
    ("usage_error", test_usage_error, False),
    ("direct_python_entry", test_direct_python_entry, False),
]


def main():
    global TINY_PNG
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="跳过需要外网的真实搜索测试")
    ap.add_argument("--only", default="", help="只跑名字包含该子串的测试")
    args = ap.parse_args()
    TINY_PNG = make_png()
    state = State(TEST_KEY)
    server = start_server(state)
    state.server = server
    passed = failed = skipped = 0
    print("dsh-lite 本地验收  root=%s" % ROOT)
    print("mock gateway: http://127.0.0.1:%d/v1" % server.server_address[1])
    for name, fn, network in ALL_TESTS:
        if args.only and args.only not in name:
            continue
        if network and args.offline:
            print("[SKIP] %-28s (需要外网，--offline 跳过)" % name)
            skipped += 1
            continue
        t0 = time.time()
        try:
            note = fn(state, server)
            print("[PASS] %-28s %5.2fs  %s" % (name, time.time() - t0, note))
            passed += 1
        except Exception as e:
            print("[FAIL] %-28s %5.2fs  %s: %s" % (name, time.time() - t0, type(e).__name__, e))
            failed += 1
            if os.environ.get("DSH_TEST_DEBUG") == "1":
                import traceback as tb
                tb.print_exc()
    server.shutdown()
    print("---- 通过 %d，失败 %d，跳过 %d ----" % (passed, failed, skipped))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
