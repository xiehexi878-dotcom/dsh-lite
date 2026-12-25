# -*- coding: utf-8 -*-
"""Offline tests for the optional Tavily search path (no real key/network)."""
import json
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import dsh_tools  # noqa: E402

passed = 0
failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("[PASS]", name)
    else:
        failed += 1
        print("[FAIL]", name, str(detail)[:400])


old_post = dsh_tools.dsh_http.post_json
old_key = os.environ.get("TAVILY_API_KEY")
old_depth = os.environ.get("TAVILY_SEARCH_DEPTH")
calls = []
fake_answer = "Tavily 的测试摘要"


def fake_post(url, payload, key, timeout=60.0, max_bytes=4 * 1024 * 1024):
    calls.append((url, payload, key, timeout, max_bytes))
    data = {
        "answer": fake_answer,
        "results": [
            {"title": "测试结果一", "url": "https://example.test/one", "content": "第一段摘要"},
            {"title": "测试结果二", "url": "https://example.test/two", "content": "第二段摘要"},
        ],
    }
    return types.SimpleNamespace(status=200, body=json.dumps(data).encode("utf-8"))


try:
    os.environ["TAVILY_API_KEY"] = "tvly-offline-test-key"
    os.environ.pop("TAVILY_SEARCH_DEPTH", None)
    dsh_tools.dsh_http.post_json = fake_post
    dsh_tools._SEARCH_CACHE.clear()
    check("loads Tavily key from env", dsh_tools._tavily_api_key() == "tvly-offline-test-key")

    out = dsh_tools.web_search("offline tavily integration test", timeout=12)
    check("web_search uses Tavily when key exists", "引擎：Tavily" in out and "测试结果一" in out, out[:500])
    check("Tavily answer is included as a lead", fake_answer in out)
    check("Tavily key not leaked in result", "tvly-offline-test-key" not in out)
    check("Tavily request shape", len(calls) == 1 and calls[0][0] == "https://api.tavily.com/search"
          and calls[0][1]["query"] == "offline tavily integration test"
          and calls[0][1]["include_answer"] is True
          and calls[0][1]["search_depth"] == "advanced", str(calls[:1])[:1000])

    # A 401 should become a clean error (key redacted) and then the normal
    # Baidu/360 path is attempted. Here we only inspect the clean error helper.
    def bad_post(url, payload, key, timeout=60.0, max_bytes=4 * 1024 * 1024):
        return types.SimpleNamespace(status=401, body=b'{"detail":"Invalid API key: tvly-offline-test-key"}')

    dsh_tools.dsh_http.post_json = bad_post
    data, err = dsh_tools._tavily_search("bad key", timeout=3)
    check("Tavily HTTP error is reported cleanly", data is None and "401" in err, err)
    check("Tavily error redacts the key", "tvly-offline-test-key" not in err)

    os.environ["TAVILY_SEARCH_DEPTH"] = "basic"
    calls.clear()
    dsh_tools.dsh_http.post_json = fake_post
    dsh_tools._tavily_search("depth test", timeout=3, key="tvly-x")
    check("Tavily depth respects env", calls and calls[0][1]["search_depth"] == "basic")
finally:
    dsh_tools.dsh_http.post_json = old_post
    if old_key is None:
        os.environ.pop("TAVILY_API_KEY", None)
    else:
        os.environ["TAVILY_API_KEY"] = old_key
    if old_depth is None:
        os.environ.pop("TAVILY_SEARCH_DEPTH", None)
    else:
        os.environ["TAVILY_SEARCH_DEPTH"] = old_depth

print("---- 通过 %d，失败 %d ----" % (passed, failed))
sys.exit(1 if failed else 0)
