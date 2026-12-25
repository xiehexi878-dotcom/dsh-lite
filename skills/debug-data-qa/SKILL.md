---
name: debug-data-qa
description: 处理年报、报表、台账、清单、找数字错误或前后矛盾、按条件统计并回答一个精确数字/日期/名称的题（例如 Debug Bench）。需要定位原始材料，逐项核对定义、时间、单位和边界。
---

# Debug / data question workflow

1. Translate the question into a precise query: which row, which date range, which unit, what counts as a match.
2. Find the primary material first (search skill can help). Prefer the original report page or official PDF.
   - For PDF text, `web_fetch` extracts text when the page is a PDF document or links to one.
   - For long pages, read the relevant section only and search for the exact field name.
3. Read the definitions in the question literally. "Of the reports, how many show value smaller than the preceding period" means compare each report's own value with the preceding year's value (and obey any exception the question gives).
4. Build a small table of the values you found, with source/year for each row. Use `calculate` for differences and `count_list` for counting if helpful.
5. Sanity-check units (millions, 万元), signs, rounding, and whether a figure belongs to the report year or the comparative previous year column.
6. If pages are blocked, use site search results or alternative mirrors; do not substitute a guessed number for missing evidence. Return the requested format only (e.g. an integer) when the question demands that.

## Reference

- `references/checklist.md` — short checklist for report comparisons.
