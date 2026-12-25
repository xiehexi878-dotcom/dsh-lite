---
name: multimodal-reading
description: 题目附带图片、截图、图表、扫描件、图片型 PDF，或 Word/Excel/PPT 文件时加载。图片已经作为真正的多模态 input part 发给模型，不能只读附件里的文字摘要。
---

# Multimodal reading

A prompt attachment is not just a filename. Images are sent as `image_url` content parts; read the actual picture, not just the extracted text notes.

## Reading images

- Map `[附件 N]` in the prompt to the image parts and text notes. Never mix numbers from different attachments.
- Read the axes, legend, units, footnotes, row labels, dates and colour key before doing arithmetic or choosing a category. For charts, state the exact series/period you used.
- For screenshots/tables, read one row at a time and cross-check totals. Copy IDs exactly (leading zeros, dashes, upper/lower case).
- If text and image disagree, trust the image for what it shows but check whether the text note is a different page/layer; report the conflict rather than silently choosing.
- If an image is unreadable, state what is unclear. Short-run OCR is only a fallback; do not invent missing digits.

## Scanned PDF and Office files

The attachment pipeline sends page images when a PDF has little extractable text, and images embedded in `.docx`, `.xlsx` and `.pptx`. Their notes list `pageN-...` / `word/media/...` names. Inspect every attached page/embedded image that matters; a document can be image-only even when the file opens normally.

For textful PDFs the text layer remains the cheap main source. If the notes say only a binary or timeout, do not pretend you read the file.

## References

- `references/checklist.md` — a short reading/verification checklist for tables, charts and mixed attachments.
