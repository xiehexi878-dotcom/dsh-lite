# -*- coding: utf-8 -*-
"""一个很小的 HTML 树和正文抽取器。

没装 BeautifulSoup/lxml 也能跑。HTMLParser 只负责把标签流变成树，
遇到没闭合的标签就往上找最近的同名标签，够应付搜索页和普通新闻页。
"""

import re
import urllib.parse
from html.parser import HTMLParser

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}
# 提取正文时直接丢掉的标签（导航、脚本之类）。
SKIP_TAGS = {
    "script", "style", "noscript", "template", "svg", "canvas", "iframe",
    "object", "embed", "nav", "footer", "aside", "form", "button", "select",
    "input", "textarea", "audio", "video", "source", "map",
}
BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "dd", "div", "dl", "dt",
    "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3",
    "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre",
    "section", "table", "tbody", "td", "tfoot", "th", "thead", "tr", "ul",
}
_LINK_LIKE = re.compile(
    r"(^|\s)(nav|menu|sidebar|side-bar|breadcrumb|crumb|footer|header|topbar|"
    r"toolbar|share|comment|login|signin|banner|advert|ads?|recommend|related|"
    r"copyright|cookie)(\s|[-_]|$)|nav|menu|footer|sidebar|breadcrumb|comment|"
    r"share|copyright|topbar|toolbar", re.I)
_GOOD_CLASS = re.compile(
    r"article|content|detail|post|news|main|entry|text|rich|body|doc|"
    r"TRS_Editor|v_news_content|vsb_content|view|zw", re.I)


class Node(object):
    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag, attrs, parent):
        self.tag = tag
        self.attrs = attrs
        self.children = []
        self.parent = parent

    def get(self, key, default=""):
        return self.attrs.get(key, default)

    @property
    def classes(self):
        return (self.attrs.get("class", "") or "").split()

    def ancestors(self):
        p = self.parent
        while p is not None:
            yield p
            p = p.parent


class _TreeBuilder(HTMLParser):
    def __init__(self):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.root = Node("#root", {}, None)
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        a = {}
        for k, v in attrs:
            a[k.lower()] = v if v is not None else ""
        node = Node(tag, a, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        a = {}
        for k, v in attrs:
            a[k.lower()] = v if v is not None else ""
        node = Node(tag, a, self.stack[-1])
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in VOID_TAGS:
            return
        # 找最近的开标签，把它和上面没闭合的都弹掉。
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if data:
            self.stack[-1].children.append(data)


def parse_html(text):
    b = _TreeBuilder()
    try:
        b.feed(text or "")
        b.close()
    except Exception:
        # HTMLParser 偶尔会被非常烂的页面噎到；已经建好的部分还能用。
        pass
    return b.root


def iter_nodes(node, tag=None, max_nodes=300000):
    """深度优先遍历。"""
    stack = [node]
    n = 0
    while stack and n < max_nodes:
        cur = stack.pop()
        n += 1
        if isinstance(cur, str):
            continue
        if tag is None or cur.tag == tag:
            yield cur
        for c in reversed(cur.children):
            if not isinstance(c, str):
                stack.append(c)


def find_first(node, tags):
    if isinstance(tags, str):
        tags = (tags,)
    for n in iter_nodes(node, max_nodes=100000):
        if n.tag in tags:
            return n
    return None


_BOILER_TAGS = {"div", "section", "ul", "ol", "header", "footer", "aside", "form", "table", "dl", "nav"}


def node_text(node, skip=None, include_links=True, skip_boilerplate=True):
    """取可见文字，块级元素之间换行。"""
    if skip is None:
        skip = SKIP_TAGS
    out = []

    def walk(n, in_link=False):
        if isinstance(n, str):
            out.append(n)
            return
        tag = n.tag
        if tag in skip:
            return
        # 很多网站不是用 <nav>，而是 div.header / ul.nav / div.menu。
        # 这些容器整块跳过，否则首页抓回来前几千字全是菜单。
        if skip_boilerplate and tag in _BOILER_TAGS:
            cl = _cls_id(n)
            if cl and _LINK_LIKE.search(cl):
                return
        if tag == "a" and not include_links:
            return
        if tag == "br":
            out.append("\n")
            return
        is_block = tag in BLOCK_TAGS
        if is_block:
            out.append("\n")
            if tag in ("td", "th"):
                out.append(" ")
        for c in n.children:
            walk(c, in_link or tag == "a")
        if is_block:
            out.append("\n")

    if isinstance(node, str):
        return node
    walk(node)
    s = "".join(out)
    s = s.replace("\xa0", " ").replace("\u3000", " ").replace("\u200b", "")
    # 去掉私用区符号（百度卡片的图标字符）
    s = "".join(ch for ch in s if not (0xE000 <= ord(ch) <= 0xF8FF))
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r" *\n *", "\n", s)
    s = re.sub(r"\n{2,}", "\n", s)
    return s.strip()


def link_text_length(node):
    total = 0
    for n in iter_nodes(node, tag="a", max_nodes=20000):
        total += len(" ".join(node_text(n).split()))
    return total


def _cls_id(node):
    return ((node.get("class") or "") + " " + (node.get("id") or "")).strip()


def meta_content(root, name=None, prop=None):
    for n in iter_nodes(root, tag="meta", max_nodes=5000):
        if name and (n.get("name") or "").lower() == name:
            return n.get("content") or ""
        if prop and (n.get("property") or "").lower() == prop:
            return n.get("content") or ""
    return ""


def page_title(root):
    t = find_first(root, "title")
    return " ".join(node_text(t, skip=set()).split()) if t is not None else ""


def extract_links(root, base_url="", max_links=28):
    """取页面里像正文链接的条目，模型可以接着 web_fetch。"""
    internal = []
    external = []
    seen = set()
    try:
        base_host = urllib.parse.urlsplit(base_url).hostname or ""
    except Exception:
        base_host = ""
    for a in iter_nodes(root, tag="a", max_nodes=30000):
        href = (a.get("href") or "").strip()
        if not href or href.startswith(("javascript:", "mailto:", "tel:", "#")):
            continue
        # 导航/页脚容器里的链接不要
        boiler = False
        for anc in a.ancestors():
            if anc.tag in _BOILER_TAGS and _LINK_LIKE.search(_cls_id(anc)):
                boiler = True
                break
        if boiler:
            continue
        if base_url:
            href = urllib.parse.urljoin(base_url, href)
        if not href.startswith(("http://", "https://")):
            continue
        if href in seen:
            continue
        txt = " ".join(node_text(a, skip=set(), skip_boilerplate=False).split())
        if len(txt) < 3 or len(txt) > 90:
            continue
        # “查看更多”这种文字没信息量，往上找一个标题给它带上。
        if txt.replace(" ", "").startswith("查看更多") or txt in ("更多", "更多>>", "更多 >"):
            for anc in a.ancestors():
                if anc.tag in ("body", "#root"):
                    break
                heads = []
                for h in iter_nodes(anc, max_nodes=300):
                    if h.tag in ("h1", "h2", "h3", "h4"):
                        ht = " ".join(node_text(h).split())
                        if 1 < len(ht) < 30:
                            heads.append(ht)
                            break
                    hc = " " + (h.get("class") or "") + " "
                    if "title" in hc.lower() or "name" in hc.lower():
                        ht = " ".join(node_text(h).split())
                        if 1 < len(ht) < 30:
                            heads.append(ht)
                            break
                if heads:
                    txt = heads[0] + " · " + txt
                    break
        seen.add(href)
        item = {"text": txt, "url": href}
        h = (urllib.parse.urlsplit(href).hostname or "")
        # 同站链接优先，避免前面几个新闻已经占满，通知公告的入口反而被挤掉。
        if base_host and h == base_host:
            internal.append(item)
        else:
            external.append(item)
    return (internal + external)[:max_links]


def extract_page(html_text, base_url=""):
    """返回 dict(title, description, text)，text 是尽量干净的正文。"""
    root = parse_html(html_text)
    title = page_title(root)
    desc = meta_content(root, name="description") or meta_content(root, prop="og:description")
    desc = " ".join(desc.split())[:500]
    body = find_first(root, ("body",)) or root

    skip = set(SKIP_TAGS)
    # header 里有时也放着正文标题，不要全丢：如果是整页抽取，只把其中的 nav 丢掉。
    candidates = []
    for n in iter_nodes(body, max_nodes=50000):
        if n.tag in ("article", "main"):
            candidates.append((n, 100))
        elif n.tag in ("div", "section", "td") and (n.get("role") or "").lower() == "main":
            candidates.append((n, 90))
        elif n.tag in ("div", "section"):
            cl = _cls_id(n)
            if cl and _GOOD_CLASS.search(cl) and not _LINK_LIKE.search(cl):
                candidates.append((n, 20))
    best = None
    best_score = 0.0
    for n, bias in candidates:
        txt = node_text(n, skip=skip)
        ln = len(txt)
        if ln < 120:
            continue
        links = link_text_length(n)
        punctuation = sum(txt.count(c) for c in "。，；！？、")
        score = ln - 1.6 * links + min(punctuation, 40) * 8 + bias
        cl = _cls_id(n)
        if cl and _LINK_LIKE.search(cl):
            score -= ln * 1.5
        if score > best_score:
            best_score = score
            best = (n, txt)
    body_text = node_text(body, skip=skip)
    chosen = ""
    if best is not None:
        chosen = best[1]
        # 只选到一小块（比如标题、摘要）时不要，退回去用 body。
        if len(chosen) < 120 or len(chosen) < min(180, len(body_text) * 0.12):
            chosen = ""
    text = chosen or body_text
    # 很多页面会夹着“首页 / 新闻 / 正文”之类；不影响模型，但把空行压一下。
    text = re.sub(r"\n{2,}", "\n", text).strip()
    links = extract_links(root, base_url=base_url, max_links=28)
    return {"title": title, "description": desc, "text": text, "links": links}


def anchors(root):
    for n in iter_nodes(root, tag="a", max_nodes=20000):
        href = (n.get("href") or "").strip()
        txt = " ".join(node_text(n).split())
        if href:
            yield n, href, txt
