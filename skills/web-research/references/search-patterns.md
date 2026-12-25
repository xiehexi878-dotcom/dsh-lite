# Search patterns

## Query ladder

If one query does not work, move down this ladder instead of repeating it:

1. **Exact entity + field**: `"机构全称" annual report 2022-23 GST liabilities raised`
2. **Document title / likely page title**: add the year, report name, `pdf`, or the document type.
3. **Primary domain words**: put the official domain words in plain text (`ato.gov.au annual report`) — do not rely on `site:` because the 360 backend ignores it.
4. **Local-language wording**: for Chinese pages try the organisation's Chinese name and a shorter phrase; for English pages add the official English name.
5. **Adjacent fact**: answer a nearby fact first (e.g. the report title), then search that exact title.

## Reading a result page

- Prefer government, university, standards body, annual-report or original-announcement pages.
- A search snippet is only a clue. The final number or name should come from an opened page; if the page cannot be opened, say what was confirmed and what is a guess.
- When a page returns a 403, captcha or timeout, try another result or query. Do not pretend you read it.
- Counts from tables: identify the exact date window, include/exclude boundary dates, and check whether the page lists more items than one screen shows.

## What usually fails

- Searching a synthetic company name from an encrypted/cipher question. The answer is inside the encrypted material; use `cryptanalysis` skill instead.
- Asking the whole question as one long query. Short, distinctive keywords work better.
- Repeating the same query after a captcha. Wait for another result or switch wording.

## A complete evidence trail (human-note style)

Good:

1. `web_search("Candidate Name 2021 annual report coverage")` → returned an official page titled `...`.
2. `web_fetch("https://official.example/report")` → the page says: `the exact line or number you rely on`.
3. Answer in one short natural paragraph: name the page/organisation, state the number, and don't dump the whole search log.

Bad: `web_search` → `web_fetch("https://www.bing.com/search?q=...")` → treat a snippet as proof. A search-results page only contains links; it is not the source.

If you cannot get the original page, say which query you tried and what the best available source actually supports. A missing source is better than a fabricated citation.
