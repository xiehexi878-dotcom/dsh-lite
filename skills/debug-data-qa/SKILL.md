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

## Counting a website list (trace-backed)

In a real WebSearch trace, the page was "本科生通知" but the list mixed original notices with many "【转发】" notices from other schools; the agent copied every date and returned 32 while the official answer was 16. I could not tell from the trace alone which inclusion rule the judge used, so do not silently guess it:

- First read the question's exact qualifier (e.g. "学院发布" vs "本科生通知") and the site's own category labels/definition. Check whether "转发" items, "公示" items, or items about other units should count. If the wording is ambiguous, report the rule you used or avoid claiming a false exact count.
- Count unique article links/titles, not just raw date strings. Use the article's publication date field, not a date in an unrelated footer/nav. A list date and a date encoded in the article URL can differ by a few days (seen in this trace); state which date field you used.
- Before finalizing, compare against any official site filter/search or a second independent count. If the numbers disagree, re-check the inclusion rule before trusting `count_list`.
- Final prose: a short direct answer in your own words, with the source page named in one clause when useful. Do not sound like a report template or list every tool step.

## Reference

- `references/checklist.md` — short checklist for report comparisons.
