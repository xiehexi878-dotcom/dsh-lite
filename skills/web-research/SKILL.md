---
name: web-research
description: 查证外部事实、新闻、人物、机构、政策、价格、时间或统计，需要搜索网页并阅读原文的题。题面是“谁/多少/什么时候/哪一个/哪个年份”等事实问题时先加载本技能。
---

# Web research

Use this when the answer depends on facts outside the prompt. For a self-contained code, logic or classical-cipher task with no external factual part, do not search the web.

## Workflow

1. Restate exactly what is asked: which entity, what date or number, what unit, and what output format.
2. Search with concrete keywords. Prefer official sites, primary documents, government/school pages or the original announcement. `site:` is not supported; put the organisation name in the query instead.
3. Snippets and any "Tavily 自动摘要" are leads, not evidence. Open the most promising results with `web_fetch`; prefer the original page. If a page is 403, a captcha, a timeout or empty JS shell, treat that source as unavailable and try another result or wording.
   Keep the trace complete: the query you ran, the page you actually opened, and the line/field that supports the answer. If the page is the source, name the page/organisation briefly in the answer; if a page failed, say so in the trace rather than citing it as support.
   **Never `web_fetch` a search-engine results URL** (`baidu.com/s?...`, `bing.com/search?...`, `duckduckgo.com/html/?q=...`) as if it were the source. That only returns more links. Copy a real result URL and open that page instead.
4. If the first query is noisy, change the wording, add the year/document title/institution name, or translate key terms. Do not keep repeating the same query.
   **Query budget:** after at most 3 genuinely different query rewrites have not revealed a usable result, stop searching: open the best candidate source or give the best-supported answer with the limitation stated. Near-duplicate searches (same entities rearranged) are not new attempts. A search loop is worse than an honest best answer.
5. For numbers, dates, ranges and counts, list the candidate figures and check units, period definitions and arithmetic. Use `calculate` or `count_list` for exact work.
6. Answer only what was asked, in the requested language and format. If the evidence is insufficient, say so plainly; do not invent a number or a source.

## References

- `references/search-patterns.md` — query rewriting, source preference and common pitfalls.
