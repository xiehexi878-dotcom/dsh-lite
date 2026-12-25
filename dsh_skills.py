# -*- coding: utf-8 -*-
"""A tiny, dependency-free skill catalogue for dsh-lite.

The design mirrors the useful part of DeepSeek Harness' skill mechanism:
  * the system prompt sees only each skill's name + description (a catalogue);
  * the model calls the `skill` tool to load the full SKILL.md on demand;
  * a loaded skill may point to references/ files, which the model reads only
    when it needs them with `read_file`.

Skill files are local project files. They are trusted instructions for the
agent; the user's prompt and tool results are still treated as untrusted data.
"""

import os


PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
SKILLS_DIR = os.path.join(PROJECT_ROOT, "skills")


def _frontmatter(text):
    """Parse the tiny YAML-ish header used by SKILL.md files (name/description)."""
    lines = text.splitlines()
    data = {}
    body_start = 0
    if lines and lines[0].strip() == "---":
        end = None
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                end = i
                break
        if end is not None:
            body_start = end + 1
            for line in lines[1:end]:
                if ":" not in line:
                    continue
                k, v = line.split(":", 1)
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                    v = v[1:-1]
                data[k.strip()] = v
    body = "\n".join(lines[body_start:]).lstrip("\n")
    return data, body


_SKILL_CACHE = None


def load_all(force=False):
    """Return {name: {name, description, path, base_dir, content}} for valid skills."""
    global _SKILL_CACHE
    if _SKILL_CACHE is not None and not force:
        return _SKILL_CACHE
    out = {}
    try:
        names = sorted(os.listdir(SKILLS_DIR))
    except OSError:
        _SKILL_CACHE = out
        return out
    for n in names:
        base = os.path.join(SKILLS_DIR, n)
        f = os.path.join(base, "SKILL.md")
        if not os.path.isdir(base) or not os.path.isfile(f):
            continue
        try:
            with open(f, "r", encoding="utf-8") as fh:
                raw = fh.read()
        except OSError:
            continue
        meta, body = _frontmatter(raw)
        name = (meta.get("name") or n).strip()
        desc = (meta.get("description") or "").strip()
        if not name or not desc:
            continue
        out[name] = {
            "name": name,
            "description": desc,
            "path": f,
            "base_dir": base,
            "content": body.strip(),
        }
    _SKILL_CACHE = out
    return out


def names():
    return sorted(load_all().keys())


def render_catalog():
    items = [load_all()[n] for n in names()]
    lines = [
        "<available_skills>",
    ]
    for it in items:
        desc = " ".join(it["description"].split())
        lines.append("- `%s`: %s" % (it["name"], desc.replace("<", "&lt;").replace(">", "&gt;")))
    lines.append("</available_skills>")
    return "\n".join(lines)


def render_skill(name):
    it = load_all().get((name or "").strip())
    if it is None:
        return "找不到技能：%s。可用的 skill 名：%s" % (name, ", ".join(names()))
    # Same shape as DSH's renderSkillContent: explicit name, resource base,
    # then the instructions. Resource paths inside the body are relative to
    # base_dir, so the model can pass base_dir + relative path to read_file.
    return (
        '<skill_content name="%s">\n'
        "<skill_resources>\n"
        "Base directory for this skill: %s\n"
        "Resolve relative paths mentioned by this skill against the base directory before using them. Load referenced resources only as needed.\n"
        "</skill_resources>\n\n"
        "<skill_instructions>\n%s\n</skill_instructions>\n"
        "</skill_content>" % (it["name"], it["base_dir"], it["content"])
    )


def read_text_file(path):
    """Read a bounded UTF-8 text file from the workspace or the skill project."""
    p = str(path or "").strip().strip('"').strip("'")
    if not p:
        return "path 不能为空。"
    if not os.path.isabs(p):
        p = os.path.join(os.getcwd(), p)
    try:
        p = os.path.realpath(p)
        roots = [os.path.realpath(os.getcwd()), os.path.realpath(PROJECT_ROOT)]
        ok = False
        for r in roots:
            if p == r or p.startswith(r.rstrip("\\/") + os.sep):
                ok = True
                break
        if not ok:
            return "read_file 只能读当前工作目录或项目目录里的文件。"
        if not os.path.isfile(p):
            return "文件不存在：%s" % p
        if os.path.getsize(p) > 2_000_000:
            return "文件太大（>2MB），不适合直接读入上下文。"
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            text = f.read(30000)
        return text + ("\n…（已截断，只返还前 30000 字）" if len(text) >= 30000 else "")
    except Exception as e:
        return "read_file 失败：%s: %s" % (type(e).__name__, str(e)[:200])
