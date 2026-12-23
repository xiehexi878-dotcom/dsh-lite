# -*- coding: utf-8 -*-
"""把 prompt 里的图文附件下载下来，变成模型能看的内容。

平台给的提示词长这样：
    核对发票金额和清单是否一致。
    ![附件 1](https://example.org/invoice.png)
    [附件 2](https://example.org/items.csv)
图片会转成 data URL 放进 image_url；csv/txt/docx/xlsx 等抽出文字放进 context。
轨迹里的用户内容只留 [附件 1] 这样的编号，不带签名链接。
"""

import base64
import io
import json
import os
import re
import time
import urllib.parse
import zipfile
import xml.etree.ElementTree as ET

import dsh_http
import dsh_html

# ![label](url "optional title") 或 [label](url)
_ATTACH_RE = re.compile(
    r"(!?)\[([^\]\n]{1,120})\]\(\s*(<?https?://[^\s)>]+>?)(?:\s+[\"'][^\"']*[\"'])?\s*\)",
    re.I)


def _num_from_label(label):
    m = re.search(r"附件\s*[#＃]?\s*(\d+)", label or "")
    return int(m.group(1)) if m else None


def find_attachments(prompt):
    """返回 (sanitized_prompt, attachments)。不修改其它文字（包括空白）。"""
    attachments = []
    used_nums = set()
    spans = []
    for m in _ATTACH_RE.finditer(prompt):
        bang, label, url = m.group(1), m.group(2), m.group(3)
        is_image = bool(bang) or ("图片" in label)
        label_clean = " ".join(label.split())
        if not is_image and "附件" not in label:
            # 普通正文里的链接不当作附件下载，保持原文。
            continue
        n = _num_from_label(label)
        if n is None:
            n = 1
            while n in used_nums:
                n += 1
        used_nums.add(n)
        raw_url = url.strip()
        if raw_url.startswith("<") and raw_url.endswith(">"):
            raw_url = raw_url[1:-1].strip()
        attachments.append({
            "label": "附件 %d" % n, "num": n, "is_image": is_image,
            "url": raw_url, "start": m.start(), "end": m.end(),
        })
        spans.append((m.start(), m.end(), "[附件 %d]" % n))
    # 从后往前替换，保留原字符串其它字符不动。
    sanitized = prompt
    for a, b, rep in reversed(spans):
        sanitized = sanitized[:a] + rep + sanitized[b:]
    # 解析一下文件名（只用于显示，不写进轨迹）
    for att in attachments:
        try:
            p = urllib.parse.urlsplit(att["url"]).path
            att["filename"] = os.path.basename(urllib.parse.unquote(p)) or att["label"]
        except Exception:
            att["filename"] = att["label"]
    return sanitized, attachments


# ---------------------------------------------------------------------------
# 各种文件的文字抽取（只用标准库，docx/xlsx/pptx 当 zip 读）
# ---------------------------------------------------------------------------

def _decode(data, content_type=""):
    return dsh_http.decode_text(data, content_type)


def _docx_text(data, limit=8000):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [n for n in z.namelist() if n.endswith("word/document.xml")]
        if not names:
            return ""
        root = ET.fromstring(z.read(names[0]))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    out = []
    for p in root.iter(ns + "p"):
        chunks = []
        for t in p.iter(ns + "t"):
            chunks.append(t.text or "")
        s = "".join(chunks).strip()
        if s:
            out.append(s)
        if sum(len(x) for x in out) > limit:
            break
    return "\n".join(out)[:limit]


def _xlsx_text(data, limit=8000):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            sr = ET.fromstring(z.read("xl/sharedStrings.xml"))
            ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
            for si in sr.iter(ns + "si"):
                shared.append("".join(t.text or "" for t in si.iter(ns + "t")))
        sheets = sorted(n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
        out = []
        ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        for sn in sheets[:4]:
            root = ET.fromstring(z.read(sn))
            out.append("[%s]" % sn)
            for row in root.iter(ns + "row"):
                vals = []
                for c in row.findall(ns + "c"):
                    t = c.get("t")
                    v = c.find(ns + "v")
                    val = v.text if v is not None and v.text is not None else ""
                    if t == "s" and val.isdigit():
                        try:
                            val = shared[int(val)]
                        except Exception:
                            pass
                    if t == "inlineStr":
                        val = "".join(x.text or "" for x in c.iter(ns + "t"))
                    vals.append(val)
                if any(str(x).strip() for x in vals):
                    out.append("\t".join(str(x) for x in vals))
                if sum(len(x) for x in out) > limit:
                    break
        return "\n".join(out)[:limit]


def _pptx_text(data, limit=8000):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = sorted(n for n in z.namelist()
                       if re.match(r"ppt/slides/slide\d+\.xml$", n))
        out = []
        for sn in names[:12]:
            root = ET.fromstring(z.read(sn))
            texts = [t.text or "" for t in root.iter()
                     if t.tag.endswith("}t")]
            out.append("[%s] %s" % (sn.rsplit("/", 1)[-1], " ".join(texts)))
        return "\n".join(out)[:limit]


def _sniff_kind(data, content_type, filename):
    ct = (content_type or "").lower()
    b = data[:16]
    if ct.startswith("image/") or b.startswith(b"\x89PNG\r\n\x1a\n") or b[:3] == b"\xff\xd8\xff" \
            or b[:6] in (b"GIF87a", b"GIF89a") or (b[:4] == b"RIFF" and b[8:12] == b"WEBP"):
        return "image"
    if b[:5] == b"%PDF-" or "pdf" in ct:
        return "pdf"
    ext = os.path.splitext(filename or "")[1].lower()
    if ext in (".docx", ".xlsx", ".pptx"):
        return ext[1:]
    if "wordprocessingml" in ct:
        return "docx"
    if "spreadsheetml" in ct:
        return "xlsx"
    if "presentationml" in ct:
        return "pptx"
    if b[:2] == b"PK\x03\x04":
        return "zip"
    if ("html" in ct) or b.lstrip()[:1] == b"<":
        return "html"
    text_ext = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".jsonl",
                ".yaml", ".yml", ".xml", ".log", ".ini", ".toml", ".py", ".js",
                ".ts", ".html", ".htm", ".sql", ".conf", ".c", ".cpp", ".java",
                ".r", ".tex", ".bib"}
    if ext in text_ext or ct.startswith("text/") or "json" in ct or "xml" in ct:
        return "text"
    return "binary"


def _image_mime(data, content_type):
    b = data[:16]
    if b.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if b[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if b[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "image/webp"
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct.startswith("image/"):
        return ct
    return "application/octet-stream"


def _image_data_url(data, content_type):
    """图片过大时用 Pillow 压一下（装了 Pillow 才会压，没装就原样）。"""
    mime = _image_mime(data, content_type)
    raw = data
    try:
        from PIL import Image  # type: ignore
        im = Image.open(io.BytesIO(data))
        w, h = im.size
        need_shrink = (len(data) > 1_500_000 or max(w, h) > 2048 or w * h > 2_500_000)
        if need_shrink:
            im.load()
            im.thumbnail((1568, 1568))
            buf = io.BytesIO()
            if im.mode in ("RGBA", "LA", "P"):
                rgba = im.convert("RGBA")
                bg = Image.new("RGB", rgba.size, (255, 255, 255))
                bg.paste(rgba, mask=rgba.split()[-1])
                im2 = bg
            else:
                im2 = im.convert("RGB")
            im2.save(buf, "JPEG", quality=82, optimize=True)
            if buf.tell() > 0 and buf.tell() < len(data):
                raw = buf.getvalue()
                mime = "image/jpeg"
    except Exception:
        # Pillow 没装或图片格式不常见：保留原始字节。
        pass
    return "data:%s;base64,%s" % (mime, base64.b64encode(raw).decode("ascii"))


def _extract_file_text(data, content_type, filename, kind, limit=6500):
    if kind == "docx":
        try:
            return _docx_text(data, limit)
        except Exception as e:
            return "[docx 解析失败：%s]" % str(e)[:120]
    if kind == "xlsx":
        try:
            return _xlsx_text(data, limit)
        except Exception as e:
            return "[xlsx 解析失败：%s]" % str(e)[:120]
    if kind == "pptx":
        try:
            return _pptx_text(data, limit)
        except Exception as e:
            return "[pptx 解析失败：%s]" % str(e)[:120]
    if kind == "pdf":
        import dsh_tools
        txt = dsh_tools._pdf_text(data, limit=limit)
        if txt:
            return txt[:limit]
        return "[PDF：当前环境没装 pypdf 或解析失败，读不出文字。文件 %d 字节。]" % len(data)
    if kind == "html":
        txt = _decode(data, content_type)
        try:
            info = dsh_html.extract_page(txt)
            s = info.get("text") or txt
            return ("标题：%s\n" % info.get("title", "")) + s[:limit]
        except Exception:
            return txt[:limit]
    if kind == "text":
        txt = _decode(data, content_type)
        return txt[:limit]
    # 不认识的：给一小段可打印文字。
    try:
        txt = _decode(data, content_type)
        printable = sum(1 for ch in txt[:1000] if ch.isprintable() or ch in "\n\t ")
        if printable > 700:
            return txt[:limit]
    except Exception:
        pass
    return "[二进制文件，%d 字节，类型 %s，未能解析成文字。]" % (
        len(data), (content_type or "未知").split(";")[0])


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------

def prepare_attachments(attachments, deadline, log=None):
    """下载并处理附件。返回 dict(images=[data_url...], notes=[text...],
    failures=[...], download_map={url: '[附件 N]'})。总耗时不超过 deadline。"""
    images = []
    notes = []
    failures = []
    dl_map = {}
    if not attachments:
        return {"images": images, "notes": notes, "failures": failures, "dl_map": dl_map}
    # 附件和模型回答之间要留时间；给附件最多 25 秒、总时间的 1/4。
    now = time.time()
    att_deadline = min(deadline - 12.0, now + min(25.0, max(3.0, (deadline - now) * 0.25)))
    cached = {}
    for i, att in enumerate(attachments):
        label = att["label"]
        url = att["url"]
        dl_map[url] = "[%s]" % label
        try:
            # HTML 里有时会写成 &amp;
            if "&amp;" in url:
                dl_map[url.replace("&amp;", "&")] = "[%s]" % label
        except Exception:
            pass
        if url in cached:
            data, ct, err = cached[url]
        else:
            remain = att_deadline - time.time()
            if remain < 1.0:
                data, ct, err = None, "", "读取附件的时间不够了"
            else:
                per = max(1.0, min(12.0, remain))
                try:
                    resp = dsh_http.get(url, headers={"Accept": "*/*"},
                                        timeout=per, max_bytes=12 * 1024 * 1024)
                    if resp.status != 200:
                        data, ct, err = None, "", "HTTP %s" % resp.status
                    elif not resp.body:
                        data, ct, err = None, "", "附件内容为空"
                    elif resp.truncated:
                        data, ct, err = None, "", "附件超过 12MB，截断了读不完整"
                    else:
                        data, ct = resp.body, resp.content_type
                        err = None
                except Exception as e:
                    data, ct, err = None, "", str(e)[:200]
            cached[url] = (data, ct, err)
        if err:
            failures.append("%s 下载失败：%s" % (label, err))
            notes.append("【%s】下载失败（%s）。如果题目依赖它，请如实说明读不到，不要瞎猜。"
                         % (label, err))
            continue
        if log:
            log("%s 已下载（%s，%d 字节）" % (label, (ct or "未知类型").split(";")[0], len(data)))
        kind = _sniff_kind(data, ct, att.get("filename") or "")
        if kind == "image" or att.get("is_image"):
            if kind != "image":
                # 提示词写的是图片但下载回来不是图片；按文件处理，但说一声。
                failures.append("%s 看起来不是图片（%s）" % (label, ct))
                notes.append("【%s】提示里标成图片，但下载内容不是可识别的图片格式（%s）。"
                             % (label, ct or "unknown"))
                continue
            try:
                da = _image_data_url(data, ct)
                images.append(da)
                notes.append("【%s】是图片，已经直接附在这条消息里。" % label)
            except Exception as e:
                failures.append("%s 图片处理失败：%s" % (label, str(e)[:120]))
                notes.append("【%s】图片处理失败：%s" % (label, str(e)[:120]))
            continue
        text = _extract_file_text(data, ct, att.get("filename") or "", kind)
        text = text or "（没有可读文字）"
        notes.append("【%s】文件 %s（%s，%d 字节）\n%s\n【%s 结束】" % (
            label, att.get("filename") or "未命名", (ct or kind).split(";")[0],
            len(data), text[:6500], label))
    return {"images": images, "notes": notes, "failures": failures, "dl_map": dl_map}


def build_user_content(sanitized_prompt, prepared):
    """没有附件时用纯字符串（兼容性最好）；有图时用 content parts。"""
    images = prepared.get("images") or []
    notes = prepared.get("notes") or []
    if not images and not notes:
        return sanitized_prompt
    parts = [{"type": "text", "text": sanitized_prompt}]
    for da in images:
        parts.append({"type": "image_url", "image_url": {"url": da}})
    if notes:
        parts.append({"type": "text", "text": "\n\n".join(notes)[:14000]})
    return parts
