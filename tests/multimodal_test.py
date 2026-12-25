# -*- coding: utf-8 -*-
"""Offline multimodal tests: real image generation, scanned PDF page images, OOXML media."""
import base64
import io
import os
import sys
import time
import types
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import dsh_attach  # noqa: E402

passed = 0
failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("[PASS]", name)
    else:
        failed += 1
        print("[FAIL]", name, str(detail)[:500])


def make_png(color=(245, 245, 245), size=(500, 700)):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, color)
    d = ImageDraw.Draw(im)
    d.rectangle([40, 60, 460, 640], outline=(30, 30, 30), width=3)
    d.line([60, 180, 440, 180], fill=(80, 80, 80), width=2)
    return im


im = make_png()
png_buf = io.BytesIO()
im.save(png_buf, "PNG")
png = png_buf.getvalue()
check("reads real PNG bytes", png.startswith(b"\x89PNG"))
check("sniffs PNG as image", dsh_attach._sniff_kind(png, "image/png", "a.png") == "image")
data_url = dsh_attach._image_data_url(png, "image/png")
check("image becomes data URL", data_url.startswith("data:image/png;base64,"))
check("data URL decodes", base64.b64decode(data_url.split(",", 1)[1])[:8] == png[:8])

# Image-only PDF, as with a scanned page: pypdf can expose its embedded page image.
pdf_buf = io.BytesIO()
im.save(pdf_buf, "PDF")
pdf = pdf_buf.getvalue()
check("sniffs PDF", dsh_attach._sniff_kind(pdf, "application/pdf", "scan.pdf") == "pdf")
check("PDF text layer is empty", dsh_attach._extract_file_text(pdf, "application/pdf", "scan.pdf", "pdf").startswith("[PDF"))
extracted = dsh_attach._pdf_page_images(pdf, max_images=4)
check("scanned PDF page becomes image", len(extracted) >= 1 and extracted[0]["mime"].startswith("image/"), str(extracted)[:200])
check("extracted page is a readable image", len(extracted[0]["data"]) > 1000)
check("page image converts to data URL", dsh_attach._image_data_url(extracted[0]["data"], extracted[0]["mime"]).startswith("data:image/"))

# A minimal OOXML package with an image under word/media.
zbuf = io.BytesIO()
with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("word/media/image1.png", png)
docx = zbuf.getvalue()
extracted2 = dsh_attach._ooxml_images(docx, "docx", max_images=4)
check("docx embedded image extracted", len(extracted2) == 1 and extracted2[0]["name"] == "word/media/image1.png", str(extracted2)[:200])
check("non-OOXML image extraction is empty", dsh_attach._ooxml_images(png, "docx") == [])

parts = dsh_attach.build_user_content("看图", {"images": [data_url, data_url], "notes": ["【附件1】两张图片"]})
imgs = [p for p in parts if p.get("type") == "image_url"]
check("multimodal user content has multiple image parts", len(imgs) == 2 and any("两张图片" in p.get("text", "") for p in parts if p.get("type") == "text"))

# Wire-level check: prepare_attachments should append the page image even though
# the PDF text layer is empty (network mocked with a SimpleNamespace response).
old_get = dsh_attach.dsh_http.get
try:
    dsh_attach.dsh_http.get = lambda *a, **k: types.SimpleNamespace(
        status=200, body=pdf, content_type="application/pdf", truncated=False)
    prepared = dsh_attach.prepare_attachments([
        {"label": "附件 1", "num": 1, "is_image": False,
         "url": "https://example.test/scan.pdf", "filename": "scan.pdf"}], time.time() + 30)
    check("prepare_attachments sends scanned PDF page image", len(prepared["images"]) == 1)
    check("prepare_attachments notes the page image", "扫描/少文字页图片" in "\n".join(prepared["notes"]))
finally:
    dsh_attach.dsh_http.get = old_get

old_get = dsh_attach.dsh_http.get
try:
    dsh_attach.dsh_http.get = lambda *a, **k: types.SimpleNamespace(
        status=200, body=docx, content_type="application/octet-stream", truncated=False)
    prepared2 = dsh_attach.prepare_attachments([
        {"label": "附件 2", "num": 2, "is_image": False,
         "url": "https://example.test/doc.docx", "filename": "doc.docx"}], time.time() + 30)
    check("prepare_attachments sends docx embedded image", len(prepared2["images"]) == 1)
    check("docx note identifies embedded media", "word/media/image1.png" in "\n".join(prepared2["notes"]))
finally:
    dsh_attach.dsh_http.get = old_get

print("---- 通过 %d，失败 %d ----" % (passed, failed))
sys.exit(1 if failed else 0)
