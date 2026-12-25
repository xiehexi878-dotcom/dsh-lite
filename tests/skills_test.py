# -*- coding: utf-8 -*-
"""Tests for the progressive-disclosure skill catalogue and read_file."""
import os
import re
import sys
import json
import time
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import dsh_skills  # noqa: E402
import dsh_tools  # noqa: E402
import dsh_lite  # noqa: E402

passed = 0
failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("[PASS]", name)
    else:
        failed += 1
        print("[FAIL]", name, detail[:500])


skills = dsh_skills.load_all(force=True)
check("required skills exist", {"web-research", "cryptanalysis", "hill-cipher",
                               "debug-data-qa", "python-computation", "multimodal-reading"} <= set(skills), str(list(skills)))
check("descriptions nonempty", all(s["description"].strip() for s in skills.values()))
check("content nonempty", all(len(s["content"]) > 100 for s in skills.values()))

cat = dsh_skills.render_catalog()
check("catalog has all names", all("- `%s`:" % n in cat for n in skills))
check("catalog is summary only", "## Working method" not in cat and "## Workflow" not in cat and len(cat) < 5000, str(len(cat)))

rendered = dsh_skills.render_skill("hill-cipher")
check("skill wrapper", '<skill_content name="hill-cipher">' in rendered and "<skill_instructions>" in rendered)
check("resource base disclosed", "Base directory for this skill:" in rendered and os.path.join(dsh_skills.PROJECT_ROOT, "skills", "hill-cipher") in rendered)
check("skill body is in loaded result", "Never call this a solved decryption unless" in rendered)
check("unknown skill returns error", "找不到技能" in dsh_skills.render_skill("no-such-skill"))

# Every referenced relative path must exist, so progressive loading is reliable.
missing = []
for s in skills.values():
    for rel in re.findall(r"`(references/[A-Za-z0-9._/-]+)`", s["content"]):
        if not os.path.isfile(os.path.join(s["base_dir"], rel)):
            missing.append((s["name"], rel))
check("all stated references exist", not missing, str(missing))

ref = os.path.join(skills["hill-cipher"]["base_dir"], "references", "hill-notes.md")
body = dsh_skills.read_text_file(ref)
check("read_file returns a reference", "Known-plaintext attack" in body and "singular" in body)
check("read_file rejects outside file", "只能读" in dsh_skills.read_text_file(r"C:\Windows\win.ini"))
check("read_file handles missing file", "文件不存在" in dsh_skills.read_text_file(os.path.join(ROOT, "skills", "nope.md")))
check("run_tool skill", "<skill_content name=\"cryptanalysis\">" in dsh_tools.run_tool("skill", {"name": "cryptanalysis"}))
check("run_tool read_file", "Known-plaintext attack" in dsh_tools.run_tool("read_file", {"path": ref}))
prompt = dsh_lite.build_system_prompt()
check("system prompt is generic+catalog", "You are an AI agent powered by DeepSeek Harness." in prompt and "<available_skills>" in prompt and "## Workflow" not in prompt)
check("no template placeholder left", "__SKILLS__" not in prompt and "__DATE__" not in prompt)
check("run_python basic", "42" in dsh_tools.run_tool("run_python", {"code": "print(6*7)"}))
check("run_python sees project modules", "khoor" in dsh_tools.run_tool("run_python", {"code": "import dsh_crypto as c; print(c._rot_alpha('hello',3))"}))
check("run_python reports stderr", "ValueError" in dsh_tools.run_tool("run_python", {"code": "raise ValueError('boom')"}))
check("run_python timeout", "超时" in dsh_tools.run_python("import time; time.sleep(2)", timeout=0.5))
check("run_python respects requested 40s budget", dsh_tools._code_budget({"timeout": 40}, 65.0) >= 39.0)
langs = dsh_tools.available_code_languages()
check("run_code language list", {"python", "powershell", "java", "javascript", "csharp"} <= set(langs), str(langs))
check("run_code python delegate", "42" in dsh_tools.run_tool("run_code", {"code": "print(6*7)", "language": "python"}))
if "powershell" in langs:
    check("run_code powershell", "42" in dsh_tools.run_tool("run_code", {"code": "Write-Output (6*7)", "language": "powershell"}))
if "java" in langs:
    check("run_code java", "42" in dsh_tools.run_tool("run_code", {"code": "public class Main{public static void main(String[] a){System.out.println(6*7);}}", "language": "java"}))
if "javascript" in langs:
    check("run_code javascript", "42" in dsh_tools.run_tool("run_code", {"code": "WScript.Echo(6*7);", "language": "javascript"}))
if "csharp" in langs:
    check("run_code csharp", "42" in dsh_tools.run_tool("run_code", {"code": "class Program { static void Main() { System.Console.WriteLine(6*7); } }", "language": "csharp"}))
check("run_code unknown language", "本机没有" in dsh_tools.run_tool("run_code", {"code": "print(1)", "language": "cobol-unknown"}))

compact_msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "q"}]
for i in range(4):
    args = json.dumps({"code": ("print('x')\n" + "x" * 5000), "timeout": 40})
    compact_msgs.append({"role": "assistant", "content": "", "tool_calls": [
        {"id": "call-%d" % i, "type": "function", "function": {"name": "run_python", "arguments": args}}]})
    compact_msgs.append({"role": "tool", "tool_call_id": "call-%d" % i, "content": "R" * 5000})
saved = dsh_lite.compact_tool_history(compact_msgs, threshold=1, keep_recent=2,
                                      arg_cap=200, result_cap=500)
check("history compaction saves chars", saved > 10000, saved)
check("old tool args are shortened", "旧参数已压缩" in compact_msgs[2]["tool_calls"][0]["function"]["arguments"])
check("old tool results are shortened", "旧工具结果已压缩" in compact_msgs[3]["content"])
check("latest tool groups stay intact", len(compact_msgs[-1]["content"]) == 5000 and
      len(compact_msgs[-2]["tool_calls"][0]["function"]["arguments"]) > 5000)
check("compaction keeps role sequence valid", [m["role"] for m in compact_msgs] ==
      ["system", "user"] + ["assistant", "tool"] * 4)

class _TimeoutThenFinal:
    def __init__(self):
        self.calls = 0
    def chat(self, messages, tools=None, tool_choice=None, timeout=None):
        self.calls += 1
        if self.calls == 1:
            raise dsh_lite.ModelError("请求超时", status=0, body="")
        return SimpleNamespace(content="FINAL", tool_calls=[], finish_reason="stop",
                               assistant_message={"role": "assistant", "content": "FINAL"})

_m = _TimeoutThenFinal()
_trace = SimpleNamespace(add=lambda *a, **k: None)
_outputs = SimpleNamespace(write=lambda *a: "")
_answer = dsh_lite.conversation_loop(_m, [{"role": "system", "content": "s"},
                                         {"role": "user", "content": "u"}],
                                    _trace, _outputs, time.time() + 70, 9, lambda *a: None)
check("timeout then final answer", _answer == "FINAL" and _m.calls == 2, getattr(_m, "calls", None))

_m2 = _TimeoutThenFinal()
_answer2 = dsh_lite.conversation_loop(_m2, [{"role": "system", "content": "s"},
                                          {"role": "user", "content": "u"}],
                                     _trace, _outputs, time.time() + 30, 9, lambda *a: None)
check("final timeout retries then succeeds", _answer2 == "FINAL" and _m2.calls == 2,
      getattr(_m2, "calls", None))

print("---- 通过 %d，失败 %d ----" % (passed, failed))
sys.exit(1 if failed else 0)
