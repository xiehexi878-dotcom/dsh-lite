# -*- coding: utf-8 -*-
"""按老师文档（还有 Runner 报错提示）写的一份“挑刺版”校验器。

它不是官方判分器，只用来在本地模拟 Runner 对 stdout / outputs / trace
的严格检查，省得到了平台才发现 seq 不连续、多了字段这类小毛病。
"""

import json
import os
import re


class ValidationError(Exception):
    pass


def _is_int(x):
    return type(x) is int


def strict_json(text):
    def no_dupes(pairs):
        d = {}
        for k, v in pairs:
            if k in d:
                raise ValueError("重复字段: %s" % k)
            d[k] = v
        return d

    def bad_constant(x):
        raise ValueError("不允许的 JSON 常量: %s" % x)

    return json.loads(text, object_pairs_hook=no_dupes, parse_constant=bad_constant)


def parse_stdout(stdout_bytes):
    try:
        text = stdout_bytes.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ValidationError("stdout 不是合法 UTF-8：%s" % e)
    if len(stdout_bytes) > 24 * 1024 * 1024:
        raise ValidationError("stdout 超过 24 MiB")
    n_open = text.count("<hb_result>")
    n_close = text.count("</hb_result>")
    if n_open == 0 and n_close == 0:
        raise ValidationError("stdout 缺少 <hb_result>...</hb_result> 结果标记")
    if n_open != 1 or n_close != 1:
        raise ValidationError("结果标记不成对或重复：open=%d close=%d" % (n_open, n_close))
    a = text.index("<hb_result>")
    b = text.index("</hb_result>")
    if b < a:
        raise ValidationError("结果标记顺序反了")
    inner = text[a + len("<hb_result>"):b]
    before = text[:a]
    after = text[b + len("</hb_result>"):]
    if "<hb_result>" in before or "</hb_result>" in before or "hb_result" in inner:
        raise ValidationError("结果块混入了重复标记或日志")
    try:
        obj = strict_json(inner.strip())
    except Exception as e:
        raise ValidationError("结果块内不是合法 JSON 对象：%s" % e)
    if not isinstance(obj, dict):
        raise ValidationError("结果块内必须是 JSON 对象")
    return obj, text


def validate_trace(trace_path, cwd, key=None):
    if not isinstance(trace_path, str) or not trace_path:
        raise ValidationError("trace 必须是非空字符串")
    if not os.path.isabs(trace_path):
        raise ValidationError("trace 必须是绝对路径: %r" % trace_path)
    if not trace_path.lower().endswith(".jsonl"):
        raise ValidationError("trace 必须以 .jsonl 结尾")
    if not os.path.isfile(trace_path):
        raise ValidationError("trace 不是可读文件: %s" % trace_path)
    raw = open(trace_path, "rb").read()
    if len(raw) > 4 * 1024 * 1024:
        raise ValidationError("trace 文件超过 4 MiB")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ValidationError("trace 不是合法 UTF-8：%s" % e)
    if not text:
        raise ValidationError("trace 是空的（至少要一条记录）")
    lines = text.splitlines()
    if len(lines) == 0:
        raise ValidationError("trace 没有记录")
    recs = []
    allowed_regular = {"seq", "turn", "time", "role", "content"}
    allowed_tool = {"seq", "turn", "time", "role", "name", "arguments", "result", "end_time"}
    allowed_roles = {"system", "user", "context", "assistant", "tool"}
    last_time = None
    for i, line in enumerate(lines):
        if line == "":
            raise ValidationError("trace 第 %d 行是空行" % (i + 1))
        try:
            r = strict_json(line)
        except Exception as e:
            raise ValidationError("trace 第 %d 行不是合法 JSON：%s" % (i + 1, e))
        if not isinstance(r, dict):
            raise ValidationError("trace 第 %d 行需要 JSON 对象" % (i + 1))
        # 必需字段
        for k in ("seq", "turn", "time", "role"):
            if k not in r:
                raise ValidationError("trace 第 %d 行缺少 %s" % (i + 1, k))
        if not _is_int(r["seq"]):
            raise ValidationError("trace 第 %d 行 seq 类型错误（应为整数）" % (i + 1))
        if r["seq"] != i:
            raise ValidationError("trace 第 %d 行 seq 应为 %d，实际是 %r" % (i + 1, i, r["seq"]))
        if not _is_int(r["turn"]) or r["turn"] < 0:
            raise ValidationError("trace 第 %d 行 turn 必须是非负整数" % (i + 1))
        if not _is_int(r["time"]) or r["time"] < 0:
            raise ValidationError("trace 第 %d 行 time 必须是非负整数" % (i + 1))
        if last_time is not None and r["time"] < last_time:
            raise ValidationError("trace 第 %d 行 time 比上一行还早" % (i + 1))
        last_time = r["time"]
        role = r["role"]
        if not isinstance(role, str) or role not in allowed_roles:
            raise ValidationError("trace 第 %d 行 role 缺失或无效: %r" % (i + 1, role))
        if role == "system" and r["turn"] != 0:
            raise ValidationError("trace 第 %d 行是首轮前系统提示，turn 应为 0" % (i + 1))
        if role != "system" and r["turn"] < 1:
            raise ValidationError("trace 第 %d 行 turn 应从 1 开始" % (i + 1))
        if role == "tool":
            extra = set(r.keys()) - allowed_tool
            if extra:
                raise ValidationError("trace 第 %d 行工具记录有多余字段: %s" % (i + 1, sorted(extra)))
            for k in ("name", "arguments", "result"):
                if k not in r:
                    raise ValidationError("trace 第 %d 行工具记录缺少 %s" % (i + 1, k))
            if not isinstance(r["name"], str) or not r["name"]:
                raise ValidationError("trace 第 %d 行 name 必须是非空字符串" % (i + 1))
            if not isinstance(r["arguments"], dict):
                raise ValidationError("trace 第 %d 行 arguments 必须是对象" % (i + 1))
            if not isinstance(r["result"], str):
                raise ValidationError("trace 第 %d 行 result 必须是字符串" % (i + 1))
            if "end_time" in r:
                if not _is_int(r["end_time"]) or r["end_time"] < r["time"]:
                    raise ValidationError("trace 第 %d 行 end_time 不能早于 time" % (i + 1))
        else:
            extra = set(r.keys()) - allowed_regular
            if role == "context":
                extra -= {"source"}
            if extra:
                raise ValidationError("trace 第 %d 行有多余字段: %s" % (i + 1, sorted(extra)))
            if "content" not in r or not isinstance(r["content"], str):
                raise ValidationError("trace 第 %d 行 content 必须是字符串" % (i + 1))
            if "source" in r and not isinstance(r["source"], str):
                raise ValidationError("trace 第 %d 行 source 必须是字符串" % (i + 1))
        recs.append(r)
    if recs[-1]["role"] != "assistant":
        raise ValidationError("trace 最后一条不是 assistant")
    if not recs[-1].get("content", "").strip():
        raise ValidationError("trace 最后一条 assistant 的 content 为空")
    if not any(r["role"] == "user" for r in recs):
        raise ValidationError("trace 里没有 user 记录")
    array_blob = json.dumps(recs, ensure_ascii=False).encode("utf-8")
    if len(array_blob) > 4 * 1024 * 1024:
        raise ValidationError("转换后的轨迹数组超过 4 MiB")
    if key and key in text:
        raise ValidationError("trace 里出现了临时凭据")
    return recs


def validate_submission(stdout_bytes, cwd, key=None):
    """返回 (obj, records, details)。不通过就抛 ValidationError。"""
    obj, text = parse_stdout(stdout_bytes)
    if key and key in text:
        raise ValidationError("stdout 里出现了临时凭据")
    need = {"answer", "outputs", "trace"}
    if set(obj.keys()) != need:
        raise ValidationError("结果字段必须恰好是 answer/outputs/trace，现在是 %s" % sorted(obj.keys()))
    ans = obj["answer"]
    if not isinstance(ans, str) or not ans.strip():
        raise ValidationError("answer 必须是非空字符串")
    if len(ans.encode("utf-8")) > 1024 * 1024:
        raise ValidationError("answer 超过 1 MiB")
    outs = obj["outputs"]
    if not isinstance(outs, list):
        raise ValidationError("outputs 必须是数组，无产物请填 []")
    if len(outs) > 100:
        raise ValidationError("outputs 最多允许 100 个文件")
    seen_paths = set()
    seen_names = set()
    total = 0
    for i, o in enumerate(outs):
        if not isinstance(o, dict) or set(o.keys()) != {"path", "content"}:
            raise ValidationError("outputs[%d] 必须恰好有 path 和 content 两个字段" % i)
        p, c = o["path"], o["content"]
        if not isinstance(p, str) or not p.strip():
            raise ValidationError("outputs[%d].path 必须是非空字符串" % i)
        if not isinstance(c, str) or not c.strip():
            raise ValidationError("outputs[%d].content 必须是非空文字简介" % i)
        if "\\" in p and not os.path.isabs(p):
            raise ValidationError("相对 outputs path 要用 / 分隔: %r" % p)
        if os.path.isabs(p):
            full = p
            submitted = os.path.basename(p)
        else:
            bits = p.split("/")
            if ".." in bits or p.startswith("/"):
                raise ValidationError("outputs[%d].path 含有非法路径段: %r" % (i, p))
            full = os.path.join(cwd, p.replace("/", os.sep))
            submitted = p
        if submitted in seen_names or p in seen_paths:
            raise ValidationError("outputs[%d].path 重复: %r" % (i, p))
        seen_names.add(submitted)
        seen_paths.add(p)
        if not os.path.isfile(full):
            raise ValidationError("outputs[%d] 文件不存在或不是普通文件: %s" % (i, full))
        try:
            size = os.path.getsize(full)
            with open(full, "rb") as f:
                f.read(1)
        except Exception as e:
            raise ValidationError("outputs[%d] 文件不可读: %s" % (i, e))
        total += size
    if total > 12 * 1024 * 1024:
        raise ValidationError("outputs 文件原始大小合计超过 12 MiB")
    recs = validate_trace(obj["trace"], cwd, key=key)
    return obj, recs, {"output_count": len(outs), "output_bytes": total,
                       "trace_records": len(recs), "stdout_bytes": len(stdout_bytes)}
