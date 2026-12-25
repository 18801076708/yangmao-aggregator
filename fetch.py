#!/usr/bin/env python3
"""零 token 羊毛聚合：抓公开 RSS -> 分类/去重 -> 生成静态站。

只用 Python 标准库。单个数据源失败只跳过该源，不影响整站。
输出：site/data.json + site/index.html（数据内嵌，离线打开也能看）。
"""
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "site"
UA = "yangmao-aggregator/1.0 (personal RSS aggregator; +https://github.com)"
TIMEOUT = 25
KEEP_DAYS = 21          # 只保留最近 N 天，避免页面无限膨胀
MAX_ITEMS = 500

# ---- 数据源（改这里增删源；type: rss=标准RSS/Atom, filter=只收标题/摘要命中关键词的条目）
SOURCES = [
    {"name": "省省吧·全部优惠", "url": "https://sheng.playai.ren/feed.xml", "limit": 250},
    {"name": "省省吧·AI大模型", "url": "https://sheng.playai.ren/feed/category/ai.xml"},
    {"name": "云天明出海", "url": "https://ytm.app/feed/",
     "filter": ["免费", "羊毛", "额度", "限免", "白嫖", "credits", "free"]},
    {"name": "WorthIt 出海羊毛周刊", "url": "https://worthit.cv/feed.xml",
     "filter": ["/weekly/item/"], "limit": 80},
    {"name": "GamerPower", "url": "https://www.gamerpower.com/rss/giveaways"},
    {"name": "LootScraper", "url": "https://feed.eikowagenknecht.com/lootscraper.xml"},
    # 以下为用户指定帖子中提到的网站（2026-12-24 实测，详见 README）
    {"name": "Techno360", "url": "https://techno360.in/feed/",
     "filter": ["free", "giveaway", "deal", "discount", "software", "license"]},
    {"name": "もくもくもこブログ", "url": "https://mokumokumoko.com/feed/",
     "filter": ["無料", "お得", "学生", "クーポン", "キャンペーン", "free"]},
    {"name": "Darrel Wilson", "url": "https://darrelwilson.com/feed/",
     "filter": ["free", "deal", "discount", "coupon", "giveaway"]},
    {"name": "V2EX", "url": "https://www.v2ex.com/feed/tab/all.xml",
     "filter": ["羊毛", "免费", "优惠", "立减金", "红包", "白嫖", "限免",
                "兑换码", "credits", "token", "会员", "free"]},
    {"name": "GitHub 搜索", "type": "github_search", "limit": 20,
     "url": "https://api.github.com/search/repositories"
            "?q=%22free+api+credits%22+OR+%22free+credits%22+OR+%22free+tier%22"
            "+in:name,description&sort=updated&order=desc&per_page=30"},
]

# ---- 分类关键词（按顺序匹配，先命中先归类；改这里调整分类）
CATEGORIES = [
    ("立减金/红包", ["立减金", "红包", "支付券", "刷卡金", "返现", "满减", "优惠券",
                     "立减", "免单", "京豆", "猫超卡", "话费券", "还款金"]),
    ("API/Token", ["token", "api", "额度", "credits", "调用量", "千帆", "百炼",
                   "方舟", "硅基流动", "openrouter", "groq", "conatus", "七牛", "tokenhub",
                   "腾讯云", "modelscope", "魔搭", "千问", "通义"]),
    ("AI会员", ["ai会员", "ai 会员", "chatgpt", "claude", "gemini", "kimi", "豆包",
                "智谱", "大模型", "ai pro", "ai plus", "copilot", "perplexity",
                "google ai", "claude duet", "duet"]),
    ("服务器/云电脑", ["服务器", "云电脑", "云主机", "vps", "oracle", "云显卡", "gpu",
                       "studio", "云服务", "ecs", "轻量应用", "azure",
                       "oracle cloud", "云服务器"]),
    ("域名/托管", ["域名", "托管", "pages", "建站", "dns", "ssl", "证书", "数据库",
                   "supabase", "neon", "对象存储", "r2"]),
    ("免费游戏", ["steam", "epic", "游戏", "giveaway", "dlc", "xbox", "gog", "手游",
                  "loot", "prime gaming"]),
    ("正版软件", ["软件", "授权", "永久版", "激活码", "license", "正版", "限免软件",
                  "winxdvd", "giveaway software"]),
    ("平台会员", ["会员", "vip", "月卡", "年卡", "premium", "plus会员", "88vip",
                  "爱奇艺", "腾讯视频", "优酷", "bilibili", "网易云", "spotify"]),
    ("优惠/兑换码", ["兑换码", "优惠码", "promo", "折扣", "优惠", "免费领", "限时免费",
                     "免费", "free", "0元", "白嫖"]),
]
DEFAULT_CATEGORY = "优惠/兑换码"


def clean_text(raw, limit=220):
    text = re.sub(r"<[^>]+>", " ", raw or "")
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def parse_date(raw):
    if not raw:
        return None
    raw = raw.strip()
    try:
        dt = parsedate_to_datetime(raw)
    except Exception:
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except Exception:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def local(tag):
    return tag.rsplit("}", 1)[-1]


def child_text(elem, names):
    for child in elem:
        if local(child.tag) in names and child.text:
            return child.text.strip()
    return ""


def entry_link(elem):
    # RSS: <link>text</link>；Atom: <link href="..."/>
    for child in elem:
        if local(child.tag) == "link":
            if child.text and child.text.strip():
                return child.text.strip()
            href = child.attrib.get("href", "").strip()
            if href:
                return href
    return ""


def fetch_github_search(src):
    """GitHub 免登录搜索 API：每小时跑一次只发 1 个请求，远低于 60 次/小时限额。"""
    req = urllib.request.Request(src["url"], headers={
        "User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        status = resp.status
        data = json.loads(resp.read().decode("utf-8"))
    items = []
    for repo in data.get("items", []):
        desc = clean_text(repo.get("description") or "", 220)
        if "free" not in (repo.get("full_name", "") + desc).lower():
            continue
        items.append({"title": repo.get("full_name", ""), "link": repo.get("html_url", ""),
                      "summary": desc, "date": parse_date(repo.get("pushed_at")),
                      "source": src["name"]})
    return status, items


def fetch_source(src):
    if src.get("type") == "github_search":
        return fetch_github_search(src)
    req = urllib.request.Request(src["url"], headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        status = resp.status
        body = resp.read()
    root = ET.fromstring(body)
    items = []
    for elem in root.iter():
        if local(elem.tag) not in ("item", "entry"):
            continue
        title = clean_text(child_text(elem, ("title",)), 160)
        link = entry_link(elem)
        if not title or not link:
            continue
        summary = clean_text(
            child_text(elem, ("description", "summary", "content")), 220)
        date = parse_date(child_text(
            elem, ("pubDate", "published", "updated", "date")))
        items.append({"title": title, "link": link, "summary": summary,
                      "date": date, "source": src["name"]})
    return status, items


def classify(item):
    text = (item["title"] + " " + item["summary"]).lower()
    for name, keywords in CATEGORIES:
        if any(k.lower() in text for k in keywords):
            return name
    return DEFAULT_CATEGORY


def main():
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=KEEP_DAYS)
    all_items, report = [], []
    for src in SOURCES:
        try:
            status, items = fetch_source(src)
            kept = items
            if src.get("filter"):
                kept = [i for i in items if any(
                    f.lower() in (i["title"] + i["summary"] + i["link"]).lower()
                    for f in src["filter"])]
            kept.sort(key=lambda i: i["date"] or now, reverse=True)
            kept = kept[:src.get("limit", 100)]
            report.append({"source": src["name"], "url": src["url"],
                           "status": status, "fetched": len(items),
                           "kept": len(kept), "error": None})
            all_items.extend(kept)
            print(f"[ok] {src['name']}: HTTP {status}, "
                  f"抓到 {len(items)} 条, 收录 {len(kept)} 条")
        except Exception as e:  # 单源失败不崩整站
            report.append({"source": src["name"], "url": src["url"],
                           "status": None, "fetched": 0, "kept": 0,
                           "error": f"{type(e).__name__}: {e}"})
            print(f"[fail] {src['name']}: {e}", file=sys.stderr)

    seen, deduped = set(), []
    for item in all_items:
        key = re.sub(r"[?#].*$", "", item["link"]).rstrip("/").lower()
        title_key = re.sub(r"\s+", "", item["title"].lower())
        if key in seen or title_key in seen:
            continue
        seen.add(key)
        seen.add(title_key)
        if item["date"] and item["date"] < cutoff:
            continue
        item["category"] = classify(item)
        deduped.append(item)

    deduped.sort(key=lambda i: i["date"] or now, reverse=True)
    deduped = deduped[:MAX_ITEMS]
    for item in deduped:
        item["date"] = item["date"].isoformat() if item["date"] else None

    counts = {}
    for item in deduped:
        counts[item["category"]] = counts.get(item["category"], 0) + 1

    data = {"generated_at": now.isoformat(), "total": len(deduped),
            "counts": counts, "sources": report, "items": deduped}
    SITE.mkdir(exist_ok=True)
    (SITE / "data.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    (SITE / "index.html").write_text(render_html(data), encoding="utf-8")
    print(f"完成：共 {len(deduped)} 条，分类 {counts}")
    return 0


def render_html(data):
    from urllib.parse import urlsplit
    from reading import MARKER, readings

    # JSON 中转义所有尖括号，原文、译文只能经 textContent 写入页面。
    payload = json.dumps(readings(data["items"]), ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("<", "\\u003c").replace(">", "\\u003e")

    tokens = (ROOT / "design-tokens.css").read_text(encoding="utf-8")
    icons = {
        "立减金/红包": "wallet", "API/Token": "code", "AI会员": "stars",
        "服务器/云电脑": "cloud", "域名/托管": "globe", "免费游戏": "game",
        "正版软件": "box", "平台会员": "crown", "优惠/兑换码": "ticket",
    }
    grounds = ("sage", "dark", "straw", "clay", "dusk", "plum", "olive")

    beijing = timezone(timedelta(hours=8))

    def icon(name):
        return f'<svg class="icon" aria-hidden="true"><use href="#i-{name}"/></svg>'

    def timestamp(value, pattern):
        if not value:
            return '<span class="unknown-date">日期未知</span>'
        dt = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(beijing)
        return (f'<time datetime="{dt.isoformat()}" title="北京时间 {dt:%Y/%m/%d %H:%M}">'
                f'{dt.strftime(pattern)}</time>')

    # 仅在渲染层打标。按快照时间计算，离线阅读与同一版线上页面保持一致。
    snapshot = datetime.fromisoformat(data["generated_at"].replace("Z", "+00:00"))

    def highlight(item):
        if not item.get("date"):
            return ""
        published = datetime.fromisoformat(item["date"].replace("Z", "+00:00"))
        age = snapshot - published
        if age > timedelta(days=7) or age < -timedelta(minutes=15):
            return ""
        title = item["title"]
        text = (title + " " + (item.get("summary") or "")).lower()
        if re.search(r"用例[：:]|评测|测评|周报|日报|【.*?】\d{4}年|\breview\b", title, re.I):
            return ""
        if re.search(r"抽奖|抽取|抽中|抽免单|抽微信|有机会|随机|邀约|受邀|邀请制|仅限受邀|"
                     r"付费试用|首月[\d$]|已过期|已结束|已失效|已领完|已下架|"
                     r"\b(expired|sold out|raffle|sweepstakes|lottery|free trial)\b", text):
            return ""
        checks = re.sub(r"无需绑卡|免绑卡|无需信用卡|免实名|无需实名|不自动续费|无需付费", "", text)
        if re.search(r"绑卡|实名|自动续费|付费|先充值|开通会员|88vip|付费会员|下单|消费满|满\s*\d+\s*元?减", checks):
            return ""
        if re.search(r"今晚|今日截止|今天截止|tonight|today only", text):
            if published.astimezone(beijing).date() != snapshot.astimezone(beijing).date():
                return ""
        if re.search(r"24\s*(小时|hours)|one day only", text) and age >= timedelta(days=1):
            return ""
        today = snapshot.astimezone(beijing).date()
        posted = published.astimezone(beijing).date()
        if re.search(r"到年底|年底截止|年末截止", text):
            if posted.year < today.year:
                return ""
            if today.month == 12 and today.day >= 24:
                return "deadline"
        # 只解析明确标为截止的日期，不把发帖时间当作有效期。
        end = re.search(r"(?:截止(?:至|到)?|限免至|有效期至)\s*(?:(20\d{2})[年./-])?"
                        r"(\d{1,2})[月./-](\d{1,2})(?!\d)", text)
        if end:
            year, month, day = end.groups()
            try:
                end_year = int(year) if year else posted.year + int(posted.month == 12 and month in ("1", "01"))
                days = (datetime(end_year, int(month), int(day)).date() - today).days
            except ValueError:
                return ""
            if days < 0:
                return ""
            if days <= 3 and re.search(r"免费|限免|赠送|免单|free", text):
                return "soon"
        if re.search(r"限时免费|限免|限时免单|free for a limited time|free to keep", text):
            return "limited"
        if re.search(r"免绑卡|无需绑卡|无需信用卡|no credit card", text) and re.search(r"免费|free", text):
            return "nocard"
        if re.search(r"无门槛|无需消费|零门槛|no purchase necessary", text):
            return "direct"
        if re.search(r"免费领取|免费领|免费授权|free license|免费兑换|免费赠送", text):
            return "claim"
        if re.search(r"永久免费|长期免费|全免费|always free|free forever", text):
            return "permanent"
        if re.search(r"免费额度|免费调用|免费使用|免费\s*api|免费\s*(?:tokens?|credits?)|"
                     r"每模型.{0,12}tokens?|free credits", text):
            if re.search(r"\d[\d,.]*\s*(?:万|[km])?\s*(?:免费\s*)?(?:tokens?|次|credits?|元额度|neurons)|"
                         r"\$\d+\s*(?:免费|credit)", title.lower()):
                return "quota"
        if age < timedelta(days=2) and re.search(r"\bgiveaway\b", title, re.I):
            return "giveaway"
        return ""

    def card(item, index):
        template = item is None
        if template:
            item = dict(title="", link="", category=DEFAULT_CATEGORY, source="", summary=" ")
        # RSS 文本只进入转义后的 HTML，不拼入可执行脚本或事件处理器。
        title = '<span class="title">' + html.escape(item["title"]) + '</span>'
        link = item["link"].strip()
        try:
            url = urlsplit(link)
            valid = url.scheme in ("http", "https") and url.hostname
        except ValueError:
            valid = False
        if valid or template:
            title = (f'<a href="{html.escape(link, quote=True)}" target="_blank" '
                     f'rel="noopener noreferrer">{title}{icon("arrow")}</a>')
        category = item["category"]
        symbol = icons.get(category, "ticket")
        source = html.escape(item["source"])
        if category == DEFAULT_CATEGORY:
            symbol = ("ticket", "gift", "mail", "book")[index % 4]
        ground = grounds[index % len(grounds)]
        plate_class = "plate dark" if ground == "dark" else "plate"
        reason = highlight(item)
        ribbon = ""
        if index == 0:
            ribbon = '''<svg class="ribbon" viewBox="0 0 26 44" aria-hidden="true">
              <path fill="var(--butter)" stroke="none" d="M4 3h20v38l-10-8-10 8Z"/>
              <path d="M2 1.5h20v38l-10-8-10 8Z"/>
            </svg>'''
        summary = html.escape(item.get("summary") or "")
        description = more = ""
        if summary:
            description = f'<p class="summary">{summary}</p>'
            more = (
                '<button class="more" hidden aria-expanded="false">'
                f'<span>展开摘要</span>{icon("down")}</button>')
        return f'''<article data-cat="{html.escape(category)}" data-reason="{reason}">
{ribbon}
  <div class="{plate_class}" style="--ground:var(--plate-{ground})" aria-hidden="true">
    <span class="serial">No. {index + 1:02d}</span>
    <svg class="sketch"><use href="#art-{symbol}"/></svg>
  </div>
  <div class="copy">
    <div class="meta"><span class="tag">{html.escape(category)}</span><span class="reason" hidden></span></div>
    <h3>{title}</h3>
{description}
    <div class="reading-tools">{more}<button class="original" hidden aria-pressed="false">看原文</button><span class="pending" hidden></span></div>
    <div class="byline">
      <span class="source">{source}</span>
      {timestamp(item.get("date"), "%m/%d %H:%M")}
    </div>
  </div>
</article>'''

    chips = "".join(
        f'<button class="chip" aria-pressed="false" data-cat="{html.escape(name)}">'
        f'{html.escape(name)}</button>' for name, _ in CATEGORIES)
    cards = "\n".join(card(item, i) for i, item in enumerate(data["items"]))
    updated = timestamp(data["generated_at"], "%Y/%m/%d %H:%M")
    return f'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#F0EAD8">
<meta name="description" content="咩咩小报，聚合公开 RSS 优惠信息，每15分钟自动更新。未经人工核实，领取条件以官方页面为准。">
<title>咩咩小报 · 自动聚合</title>
<style>
{tokens}
''' + '''
* { box-sizing: border-box }
[hidden] { display: none !important }
html { -webkit-text-size-adjust: 100%; scroll-padding-top: 82px }
body, h1, h2, h3, p { margin: 0 }
body { background: var(--paper); font: var(--aside)/1.5 var(--serif); color: var(--ink); font-synthesis: none }
button, input { font: inherit; color: inherit; border: 0; padding: 0; background: none }
button { cursor: pointer }
a { color: inherit; text-decoration: none }
a:hover, .more:hover, #reset:hover { text-decoration: underline; text-underline-offset: 3px }
:focus-visible { outline: 2px solid var(--ink); outline-offset: 3px; border-radius: 3px }
.wrap { width: min(var(--content), 100% - 2 * var(--margin)); margin-inline: auto }
.icon, .sketch, .brand, .ribbon, .scene {
  fill: none; stroke: currentColor; stroke-width: 1.75; stroke-linejoin: round; stroke-linecap: round;
}
.icon { flex: none; width: 1em; height: 1em; vertical-align: middle }
h1, h2, h3, b, .chip[aria-pressed=true] { font-weight: 700 }
.label, .tag, .byline, .more, #count {
  font: 500 var(--label)/1.5 var(--sans); letter-spacing: var(--tracking); color: var(--secondary);
}
.mast, .name, .search, .sync, .toolbar, .views, .byline, .status, .more, .meta { display: flex; align-items: center }
.mast { padding-block: var(--s10); gap: var(--s9) }
.name { gap: var(--s4) }
.brand { height: 54px; width: 54px }
h1 { font-size: var(--display); line-height: 1.15; letter-spacing: -.5px }
.updated { display: block; margin-bottom: 3px; font-variant-numeric: tabular-nums }
.status { margin-left: auto; gap: var(--s8) }
.total { font: 500 var(--time)/1.3 var(--sans); color: var(--secondary); letter-spacing: .5px }
.total b { font: bold var(--section)/1 var(--serif); color: var(--ink) }
.sync { gap: var(--s2); color: var(--green); font-weight: 600 }
.sync::before { content: ""; width: 7px; height: 7px; background: currentColor; border-radius: 50% }
.search {
  width: min(30%, 360px); height: 43px; gap: var(--s3); border-bottom: 1.5px solid var(--hairline);
  margin-left: var(--s4);
}
.search:focus-within, .search:has(input:not(:placeholder-shown)) { border-color: var(--ink) }
.search > .icon { font-size: 19px }
input { flex: 1; width: 0; height: 100%; font: bold var(--action)/1.2 var(--serif); outline: none !important }
input::placeholder { font: italic 400 var(--tab)/1.4 var(--serif); color: var(--secondary) }
input::-webkit-search-cancel-button { display: none }
#clear, .view { width: 38px; height: 38px; font-size: var(--row); flex: none }
kbd { color: var(--secondary); font: italic var(--action) var(--serif); padding-right: 6px }
.search:focus-within kbd { display: none }

/* 头条贴纸与手绘插图 */
.lead {
  display: grid; grid-template-columns: minmax(0, 1.55fr) minmax(0, 1fr);
  gap: 4%; align-items: center; margin-bottom: var(--s4);
}
.scene { width: 100%; height: 188px }
.lead article {
  position: relative; background: var(--sticker); border: var(--sticker-edge); box-shadow: var(--sticker-shadow);
  border-radius: var(--radius-hero); padding: var(--s8); gap: var(--s9); align-items: center;
}
.lead .plate { width: 100px; transform: rotate(-3deg); margin-left: 3px }
.lead .tag { color: var(--ink) }
.lead .meta::before { content: "最新收录"; font: 600 var(--label)/1.5 var(--sans); letter-spacing: .5px }
.lead .meta { justify-content: flex-start; gap: var(--s3); margin-right: var(--s10) }
.lead .tag::before { content: "·"; margin-right: var(--s3) }
.lead h3 { font-size: var(--heading); margin-block: 6px }
.lead .byline { margin-top: var(--s5) }
.ribbon { display: none }
.lead .ribbon { display: block; position: absolute; width: 25px; height: 44px; top: -9px; right: 22px }

/* 分类一律为文字标签。屏幕窄时分行，避免首尾被遮盖。 */
.filters { z-index: 2; position: sticky; top: 0; background: var(--paper) }
.chips {
  display: flex; flex-wrap: wrap; align-items: center; column-gap: clamp(20px, 2.4vw, 36px);
  padding-block: var(--s3) var(--s5); border-bottom: var(--rule);
}
.chip { font: italic var(--tab)/1.3 var(--serif); color: var(--secondary); white-space: nowrap; min-height: 40px }
.chip[aria-pressed=true] { color: var(--ink); font-style: normal }
/* 同时预留斜体和粗体的字宽，选中分类时不会把相邻按钮挤到下一行。 */
.chip::before {
  content: attr(data-label); display: block; height: 0; visibility: hidden;
  font-weight: 700; font-style: normal;
}
.chip[aria-pressed=true]::before { font-weight: 400; font-style: italic }
.chip, .view { position: relative }
.chip[aria-pressed=true]::after, .view[aria-pressed=true]::after, .empty p::after {
  content: ""; display: block; height: 6px;
  background: var(--wave) repeat-x left center;
}
.chip[aria-pressed=true]::after { position: absolute; inset: auto 0 1px }
.toolbar { justify-content: space-between; margin-block: var(--s7) var(--s5) }
h2 { font-size: var(--section); line-height: 1.3 }
#feeds { display: flex; align-items: center; gap: var(--s9); flex-wrap: wrap }
.feed {
  display: inline-flex; gap: var(--s2); align-items: center; position: relative;
  font: inherit; font-weight: 500; color: var(--secondary); min-height: 44px;
}
.feed[aria-pressed=true], .feed:hover { color: var(--ink) }
.feed[aria-pressed=true] { font-weight: 700 }
.feed[aria-pressed=true]::after {
  content: ""; position: absolute; inset: auto 0 0; height: 6px;
  background: var(--wave) repeat-x left center;
}
.feed .icon { width: 1em; height: 1em; color: var(--ink) }
#count { font-size: var(--time) }
.reason { font: 600 var(--time)/1.5 var(--sans); color: var(--warm-ink) }
.reason::before { content: ""; display: inline-block; width: 7px; height: 7px; margin-right: 5px;
  border: 1px solid var(--ink); border-radius: 50%; background: var(--butter) }
#list .meta { flex-wrap: wrap }
#focus-note { color: var(--secondary); margin: 0 0 var(--s8); font-size: var(--aside) }
@media (max-width:699px) {
  #feeds { gap: var(--s4); font-size: var(--action) }
  #feeds .feed { gap: var(--s1) }
}
.views { gap: var(--s2) }
.view { color: var(--secondary); font-size: 19px }
.view[aria-pressed=true], .chip:hover, .view:hover { color: var(--ink) }
.view[aria-pressed=true]::after { width: 22px; position: absolute; left: 8px; bottom: -1px }
#list {
  display: grid; grid-template-columns: repeat(3,minmax(0,1fr));
  column-gap: clamp(24px, 3vw, 44px); row-gap: var(--s8);
}
article { display: flex; min-width: 0; gap: var(--s6); align-items: flex-start; overflow-wrap: anywhere }
.copy { min-width: 0; flex: 1 }
#list .copy { display: flex; align-self: stretch; flex-direction: column }
#list .byline { margin-top: auto; padding-top: var(--s3) }
.more { align-self: flex-start }
#list article { padding-bottom: var(--s8); position: relative; --size: 80px }
#list article::after {
  content: ""; position: absolute; bottom: 0; left: calc(var(--size) + var(--s6)); right: 0; border-bottom: var(--rule);
}
.plate {
  flex: none; position: relative; width: var(--size); aspect-ratio: 3/4;
  background: var(--ground); color: var(--ink); --subject: var(--sheet);
  border: var(--plate-edge); border-radius: var(--radius-plate); box-shadow: var(--plate-shadow);
}
.dark { color: var(--butter); --subject: var(--dark-subject) }
.plate::before { content: ""; position: absolute; inset: 5px; border: .9px solid; opacity: .55; border-radius: 4px }
.serial { position: absolute; top: 10%; width: 100%; text-align: center; font: italic var(--label)/1.4 var(--serif) }
.sketch { position: absolute; width: 82%; left: 9%; top: 26%; height: 65%; stroke-width: 2 }
.meta { justify-content: space-between; gap: var(--s2) }
.tag { color: var(--secondary); font-weight: 600 }
h3 { text-wrap: pretty; font-size: var(--row); line-height: 1.35; margin: var(--s1) 0 6px }
h3 a { position: relative; display: block; padding-right: 19px }
a .icon { position: absolute; right: 0; top: .25em; font-size: 14px }
.lead a .icon { font-size: 16px }
.lead h3 { margin-right: 12px }
.summary {
  color: var(--secondary); font: italic var(--aside)/1.55 var(--serif);
  display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden;
}
.summary.open { display: block }
.more { gap: var(--s1); color: var(--warm-ink); padding: 5px 0; font-size: var(--time) }
.more[aria-expanded=true] .icon { transform: rotate(180deg) }
.byline { gap: var(--s1) var(--s3); justify-content: space-between; flex-wrap: wrap; margin-top: var(--s3) }
.byline time { font-size: var(--time); letter-spacing: 0; font-variant-numeric: tabular-nums }
.source { overflow-wrap: anywhere }
#list.rows { grid-template-columns: minmax(0,1fr) }
#list.rows article { --size: 40px }
.rows .plate { border-radius: var(--radius-row); box-shadow: var(--small-shadow) }
.rows .plate::before, .rows .serial { display: none }
.rows .sketch { height: 100%; top: 0 }
.empty {
  max-width: 440px; margin: 48px auto; padding: var(--s10) var(--s6); text-align: center;
  background: var(--sticker); transform: rotate(-1.4deg); box-shadow: var(--sticker-shadow);
  border: var(--sticker-edge); border-radius: var(--radius-note);
}
.empty > .icon { font-size: var(--heading); margin-bottom: var(--s3) }
.empty p { font: bold var(--action)/1.5 var(--hand) }
.empty p::after { width: 76px; margin: var(--s2) auto var(--s6) }
#reset { color: var(--warm-ink); padding: var(--s2); font: italic var(--tab) var(--serif) }
footer { text-align: center; padding-block: 42px; color: var(--secondary); font: var(--time)/1.8 var(--sans); text-wrap: balance }
#top {
  position: fixed; bottom: max(20px,env(safe-area-inset-bottom)); right: 20px; z-index: 1;
  width: 38px; height: 38px; background: var(--sticker); border: 1.5px solid var(--ink);
  border-radius: var(--round); font-size: var(--row);
}
@media(max-width:1099px) {
  :root { --margin: 3.5vw }
  #list { grid-template-columns: repeat(2,minmax(0,1fr)) }
  .status { flex-direction: column; gap: 4px; align-items: flex-end }
  .mast { gap: var(--s6) }
  .lead { grid-template-columns: minmax(0,1.75fr) minmax(0,1fr); gap: 3% }
  .lead article { padding: var(--s6); gap: var(--s6) }
  .lead .plate { width: 92px }
  .chips { column-gap: var(--s8) }
}
@media(max-width:979px) {
  .filters { position: static }
  .chips { justify-items: start; justify-content: space-between; display: grid; grid-template-columns: repeat(5,auto) }
  .search { width: 34% }
  kbd { display: none }
  .lead { grid-template-columns: minmax(0,1fr) }
  .scene { display: none }
  .lead .byline { margin-top: var(--s3) }
}
@media(max-width:699px) {
  :root { --margin: 20px; --display: 22px; --label: 10px; --section: 20px }
  .wrap { max-width: 560px }
  .mast { flex-wrap: wrap; padding-block: var(--s8) var(--s9); gap: var(--s3) var(--s1) }
  .brand { width: 40px; height: 40px }
  .updated, .sync { font-size: var(--fine) }
  .name { gap: var(--s3) }
  .total b { font-size: var(--row) }
  .search { margin: 0; width: 100%; height: 39px }
  .lead { margin-bottom: var(--s2) }
  .lead .plate { width: clamp(84px, 21.5vw, 92px); margin: 0 }
  .lead h3 { font-size: var(--row); margin-right: 0 }
  .lead a .icon { top: .2em; font-size: 14px }
  .lead .ribbon { height: 36px; top: -8px; right: 14px }

  .lead .meta { gap: 6px }
  .lead .tag::before { margin-right: 6px }
  .lead .byline { font-size: var(--fine); margin-top: var(--s2) }
  .lead .summary { -webkit-line-clamp: 2 }
  .chips { display: flex; gap: 0 var(--s7); padding-block: var(--s2) var(--s3); justify-content: flex-start }
  .chip { font-size: var(--tab); min-height: 38px }
  .toolbar { margin-block: var(--s6) var(--s5) }
  #list { grid-template-columns: minmax(0,1fr) }
  #list article { --size: 80px }
  .views { display: none }
  .more { min-height: 34px }
}
@media(max-width:369px) {
  :root { --margin: 16px }
  .name { gap: var(--s2) }
  .label { letter-spacing: 0 }
  .brand { width: 34px; height: 34px }
  .lead article { padding: var(--s4); gap: var(--s4) }
  .lead .plate { width: 66px }
  .lead .plate::before, .lead .serial { display: none }
  .lead .sketch { height: 100%; top: 0 }
  .lead .meta { margin-right: 15px; flex-wrap: wrap }
  .lead .ribbon { right: 8px }
  #list article { --size: 40px }
  #list .plate::before, #list .serial { display: none }
  #list .plate { border-radius: var(--radius-row); box-shadow: var(--small-shadow) }
  #list .sketch { height: 100%; top: 0 }
}
/* 阅读语言与单条原文切换 */
.languages, .reading-tools { display: flex; align-items: center; gap: var(--s4) }
.languages { flex: none; margin-left: var(--s1) }
.languages .icon { font-size: var(--row) }
.languages button {
  position: relative; color: var(--secondary); font: italic var(--tab) var(--serif);
  white-space: nowrap; height: 40px;
}
.languages button[aria-pressed=true] { color: var(--ink); font-style: normal; font-weight: 700 }
.languages button[aria-pressed=true]::after {
  content: ""; position: absolute; inset: auto 0 1px; height: 6px;
  background: var(--wave) repeat-x left center;
}
.reading-tools { flex-wrap: wrap; gap: 0 var(--s5) }
.original { font: 500 var(--time)/1.5 var(--sans); padding: 5px 0; color: var(--secondary) }
.original:hover { text-decoration: underline; text-underline-offset: 3px }
.pending { color: var(--secondary); font-size: var(--time) }
.translation-note { margin-top: var(--s10); color: var(--secondary); text-align: center; font-size: var(--time) }
footer { padding-top: var(--s3) }
:lang(en) .lead .meta::before { content: "Latest" }
html[lang=en] .chips { column-gap: clamp(14px, 1.6vw, 26px) }
html[lang=en] .search input::placeholder { font-size: var(--aside) }
@media(min-width:1100px) {
  .name, .status { flex: none }
  .search { min-width: 0 }
}
@media(min-width:390px) and (max-width:419px) {
  html[lang=en] h1 { font-size: var(--section) }
}
@media(max-width: 1099px) {
  .mast { gap: var(--s4) }
  .search { flex: 1; min-width: 0; margin-left: 0 }
  .languages { gap: var(--s2) }
  html[lang=en] .chips { display: grid; grid-template-columns: repeat(5,auto); justify-content: space-between; justify-items: start }
  html[lang=en] .chips { row-gap: 2px }
}
@media(max-width: 820px) {
  .mast { display: grid; grid-template-columns: 1fr auto }
  .search { width: 100% }
  .languages { justify-content: flex-end; gap: var(--s3) }
}
@media(max-width: 699px) {
  .mast { gap: var(--s2) var(--s3) }
  .languages { gap: var(--s2) }
  html[lang=en] .chips { display: grid; grid-template-columns: repeat(5,auto); justify-content: space-between; justify-items: start }
  .languages button { font-size: var(--aside) }
  .original { min-height: 34px }
  .reading-tools { gap: 0 var(--s3) }
  input::placeholder, html[lang=en] .search input::placeholder { font-size: var(--time) }
  .search { gap: 6px }
  .search > .icon { font-size: var(--row) }
  .status { text-align: right }
  .sync { white-space: nowrap }
  html[lang=en] .chip { font-size: var(--aside) }
  html[lang=en] .chips { display: flex; justify-content: flex-start; column-gap: var(--s7) }
}
@media(max-width: 389px) {
  .languages .icon { display: none }
  html[lang=en] .name { gap: 6px }
  html[lang=en] h1 { font-size: var(--action) }
  html[lang=en] .sync { font-size: 9px; letter-spacing: 0; gap: 4px }
  html[lang=en] .updated { font-size: 9px; letter-spacing: 0 }
  html[lang=en] .brand { width: 30px; height: 30px }
  .lead .meta { flex-wrap: wrap }
  .lead .tag::before { content: none }
}
#refresh {
  display: inline-flex; align-items: center; justify-content: center; gap: var(--s1);
  color: var(--ink); font: 600 var(--time) var(--sans); white-space: nowrap;
  min-width: 38px; min-height: 38px; padding-inline: var(--s2);
}
#refresh .icon { width: 17px; height: 17px; stroke-width: 2 }
#refresh:hover span { text-decoration: underline; text-underline-offset: 4px }
#refresh:disabled { cursor: progress; color: var(--secondary) }
@media (prefers-reduced-motion: no-preference) {
  #refresh[aria-busy] .icon { animation: spin 1s linear infinite }
  @keyframes spin { to { transform: rotate(360deg) } }
}
#refresh-status {
  position: fixed; z-index: 4; bottom: max(28px, env(safe-area-inset-bottom));
  left: 50%; transform: translateX(-50%); width: max-content; max-width: calc(100% - 40px);
  color: var(--paper); background: var(--ink); border-radius: var(--radius-note);
  font: 500 var(--aside)/1.5 var(--sans); padding: var(--s3) var(--s7);
  pointer-events: none; text-align: center;
}
#refresh-status:empty { display: none }
@media (max-width:1099px) {
  .status { display: grid; grid-template-columns: auto auto; align-items: center; gap: 5px var(--s2) }
  .sync { grid-column: 1 / -1; grid-row: 2; justify-self: end }
  .total { text-align: right; white-space: nowrap }
  #refresh { grid-column: 2; grid-row: 1; padding: 0; margin-block: -7px }
}
@media (max-width:389px) {
  html[lang=en] #refresh span { display: none }
  html[lang=en] #refresh { justify-content: flex-end }
}
/* 收藏入口与卡片书签 */
#saved .icon, .save[aria-pressed=true] .icon { fill: var(--butter) }
.save {
  display: inline-flex; align-items: center; justify-content: flex-end; margin-left: auto;
  min-width: 5em; min-height: 36px; gap: var(--s1); white-space: nowrap;
  color: var(--secondary); font: 500 var(--time)/1.5 var(--sans);
}
.save .icon { font-size: var(--row) }
.reading-tools .more { align-self: center }
.lead .ribbon { cursor: pointer }
.save[aria-pressed=true], .save:hover { color: var(--ink); font-weight: 600 }
.save:hover .icon { fill: var(--butter) }
#saved-tools {
  display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
  margin: 0 0 var(--s8); gap: var(--s1) var(--s6); color: var(--secondary);
  font: var(--time)/1.6 var(--sans);
}
#saved-tools button { min-height: 36px; text-decoration: underline; text-underline-offset: 4px; color: var(--ink) }
#saved-tools button + button { margin-left: var(--s7) }
#saved-tools button:disabled { opacity: .5; cursor: default }
#refresh-status button { pointer-events: auto; color: var(--butter); margin-left: var(--s5); text-decoration: underline }
#count:empty { display: none }
@media(max-width:699px) {
  #feeds { width: 100%; column-gap: var(--s6); row-gap: 0 }
  #count { margin-left: auto }
  .save { min-height: 40px }
}
@media(max-width:439px) {
  #feeds { justify-content: space-between; column-gap: var(--s2) }
  #count { flex-basis: 100%; margin-top: var(--s2) }
  #saved-tools { margin-bottom: var(--s4) }
}
@media(max-width:374px) {
  #feeds { font-size: var(--row) }
}
#sync-box {
  display: flex; align-items: center; justify-content: space-between; gap: var(--s3); flex-wrap: wrap;
  background: var(--sheet); border: var(--sticker-edge); border-radius: var(--radius-note);
  margin-bottom: var(--s3); padding: var(--s3) var(--s6);
  font: var(--time)/1.6 var(--sans); overflow-wrap: anywhere;
}
#sync-box div { display: flex; align-items: center; flex-wrap: wrap; gap: var(--s4) }
#sync-box button { font-weight: 600; min-height: 38px; text-decoration: underline; text-underline-offset: 3px }
#sync-box button:disabled { opacity: .6; cursor: default }
#sync-box #sync-login, #sync-box #sync-copy {
  background: var(--butter); padding: 0 var(--s5); border-radius: var(--radius-row);
  border: 1px solid var(--ink); text-decoration: none;
}
#auth-dialog {
  width: min(400px, 92vw); padding: var(--s9); color: var(--ink);
  background: var(--sticker); box-shadow: var(--sticker-shadow); border: var(--sticker-edge);
  border-radius: var(--radius-hero); font: var(--aside)/1.6 var(--sans);
}
#auth-dialog::backdrop { background: rgb(34 35 34 / 40%) }
#auth-title { font-family: var(--serif); margin-right: var(--s10) }
#auth-close { position: absolute; right: var(--s3); top: var(--s3); width: 40px; height: 40px; font-size: var(--action) }
#auth-info, #auth-notice { margin-top: var(--s3); color: var(--secondary) }
#auth-notice { font-size: var(--time); border-top: var(--rule); padding-top: var(--s3) }
#auth-fields { margin: 0; padding: 0; border: none; min-width: 0 }
#auth-fields label { display: block; margin-top: var(--s5); font-weight: 600 }
#auth-fields input, #auth-submit {
  display: block; width: 100%; padding: var(--s3); border-radius: var(--radius-row);
  margin-top: var(--s1); border: 1px solid var(--hairline); background: var(--sheet); font: 400 var(--row) var(--sans);
}
#auth-submit { margin-top: var(--s7); background: var(--butter); border-color: var(--ink); font-weight: 600; min-height: 44px }
#auth-fields:disabled { opacity: .6 }
.auth-actions { display: flex; justify-content: space-between; gap: var(--s2); margin-top: var(--s2) }
.auth-actions button { min-height: 40px; text-decoration: underline; text-underline-offset: 4px; font-size: var(--time) }
#auth-msg:not(:empty) { padding: var(--s2) var(--s3); border-left: 3px solid var(--butter); background: var(--sheet) }
</style>
</head>
<body>
<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true">
<defs>
  <symbol id="i-bookmark" viewBox="0 0 24 24"><path d="M5 3.5Q5 2 6.5 2h11Q19 2 19 3.5V22l-7-5-7 5Z"/></symbol>
  <symbol id="art-ticket" viewBox="0 0 80 80">
    <g transform="rotate(-16 40 40)">
      <path fill="var(--subject)" d="M6 19h68v14c-10 0-10 15 0 15v14L6 61V48c11 0 11-15 0-15Z"/>
      <path d="M50 19v6m0 5v6m0 5v6m0 5v9M24 50l16-20"/>
      <circle cx="26" cy="34" r="4"/><circle cx="38" cy="46" r="4"/>
      <path stroke-width="1.2" d="M55 29h13m-13 4h8m-8 20 5-9m-3 13 7-13m-3 13 6-10m-2 10 4-7"/>
    </g>
  </symbol>
  <symbol id="art-wallet" viewBox="0 0 80 80">
    <path fill="var(--subject)" d="M12 23 55 8l4 19H12Zm-6 8q-1-10 10-10l48 1v39L13 64q-7 0-7-7Z"/>
    <path d="M7 26q1 6 10 5l49-1M17 26l40 1" />
    <path fill="var(--subject)" d="M68 38q-22-3-22 7-1 10 21 8l4-1V39Z"/>
    <circle cx="55" cy="45" r="2.5" fill="currentColor"/>
    <path stroke-width="1.1" d="m11 58 3-6m0 7 5-8m0 8 6-10m-1 10 6-10m-1 10 6-10m-2 10 6-10m-2 10 6-9m-1 9 4-6"/>
  </symbol>
  <symbol id="art-code" viewBox="0 0 80 80">
    <path fill="var(--subject)" d="m8 18 9-6 51 2q4 0 4 5l-2 40-9 7L8 64Z"/>
    <path d="m9 18 53 2-1 46M62 20l8-5M9 30l52 1M15 24h1m5 0h1m5 0h1"/>
    <path stroke-width="2.8" d="m25 41-7 6 7 6m18-12 7 6-7 6M38 38l-7 18"/>
    <path stroke-width="1.2" d="m64 38 5-9m-5 15 5-9m-5 15 5-9m-5 15 5-9m-5 14 5-9"/>
  </symbol>
  <symbol id="art-stars" viewBox="0 0 80 80">
    <g transform="rotate(6 40 40)">
      <path fill="var(--subject)" d="M16 28q-11 3-10 15 1 9 12 8m46-24q11 2 10 15 0 9-10 9M14 30q0-10 11-10h29q12 0 12 13v15q0 12-11 12H25q-10 0-11-12Z"/>
      <path d="M40 19V9m-9 42q9 7 17 0"/>
      <circle cx="40" cy="7" r="4" fill="var(--subject)"/>
      <rect x="20" y="28" width="40" height="17" rx="8" fill="currentColor"/>
      <path stroke="var(--subject)" stroke-width="4" d="M32 35v4m16-4v4"/>
      <path stroke-width="1.1" d="m47 58 6-10m-2 10 6-10m-2 10 6-11m-1 9 4-7"/>
    </g>
  </symbol>
  <symbol id="art-cloud" viewBox="0 0 80 80">
    <path fill="var(--subject)" d="M8 48C2 34 11 21 24 23q5-17 21-14 13 2 16 18 17 4 12 20-3 9-14 9l-37 1Q11 57 8 48Z"/>
    <path stroke-width="1.2" d="m38 53 5-9m0 9 6-11m-1 11 6-11m-1 11 7-12m-2 12 6-12m-1 11 6-11"/>
    <path d="M18 39q2-9 12-11m-12 36h44m-38 5h19m6 0h6"/>
  </symbol>
  <symbol id="art-globe" viewBox="0 0 80 80">
    <g transform="rotate(-22 40 36)">
      <circle cx="40" cy="35" r="25" fill="var(--subject)"/>
      <ellipse cx="40" cy="35" rx="12" ry="25"/>
      <path d="M16 35h48M20 21q22 7 39 0M20 49q18-7 39 0M40 10V4c44 0 44 62 0 62v-6"/>
      <path stroke-width="1" d="m39 58 5-10m0 9 6-11m-1 10 5-9m-1 7 4-6"/>
    </g>
    <path d="M41 64v6m-16 3q13-5 31 0Z"/>
  </symbol>
  <symbol id="art-game" viewBox="0 0 80 80">
    <g transform="rotate(-11 40 40)">
      <path fill="var(--subject)" d="M7 47C11 20 18 15 32 22h17q19-10 24 26 4 28-16 10l-8-8H31Q0 79 7 47Z"/>
      <path d="M17 34h5v-6h6v6h5v6h-5v5h-6v-5h-5Z" fill="currentColor"/>
      <circle cx="51" cy="39" r="3"/><circle cx="60" cy="33" r="3"/>
      <path d="M37 42h6m-6-5h6"/>
      <path stroke-width="1.1" d="m53 50 4-7m-1 10 5-9m-2 12 7-12m-4 15 7-12m-4 14 6-10m-3 11 4-7"/>
    </g>
  </symbol>
  <symbol id="art-box" viewBox="0 0 80 80">
    <path fill="var(--subject)" d="m10 23 33-13 28 12-1 37-34 12-26-14Z"/>
    <path d="m10 23 26 12 35-13M36 35v36M22 28l34-13m-34 13v13l6 3V31l34-13"/>
    <path stroke-width="1.2" d="m39 48 6-12m-6 19 11-20M39 62l17-30M42 64l20-34M48 62l19-32M54 60l13-23m-7 21 7-13m-2 12 2-6"/>
  </symbol>
  <symbol id="art-crown" viewBox="0 0 80 80">
    <g transform="rotate(8 40 40)">
      <path fill="var(--subject)" d="m9 24 18 13 12-22 13 22 19-16-8 39q-23 5-46 0Z"/>
      <circle cx="9" cy="23" r="4" fill="var(--subject)"/><circle cx="39" cy="14" r="4" fill="var(--subject)"/>
      <circle cx="71" cy="20" r="4" fill="var(--subject)"/>
      <path d="M16 52q22 5 48-1M39 32l6 8-6 8-6-8Z"/>
      <path stroke-width="1.2" d="m44 60 3-6m1 6 3-6m1 6 4-7m0 6 4-7m0 7 4-7"/>
    </g>
  </symbol>
  <symbol id="art-book" viewBox="0 0 80 80">
    <g transform="rotate(-13 40 40)">
      <path fill="var(--subject)" d="M18 11q0-5 9-5h37v57l-6 6H25q-7-1-7-6Z"/>
      <path d="M18 15q1-5 9-4h32v57M59 11l5-5M26 11v57M34 33h17m-17 6h10M34 21h17v6H34Z"/>
      <path stroke-width="1.2" d="m31 65 5-9m0 9 6-11m-1 11 7-12m-2 12 8-14m-3 14 5-9m5 9 1-49"/>
    </g>
  </symbol>
  <symbol id="art-mail" viewBox="0 0 80 80">
    <g transform="rotate(8 40 40)">
      <path fill="var(--subject)" d="m7 27 33-20 33 21-1 35H7Z"/>
      <path fill="var(--subject)" d="M17 32V14h46v20L40 50Z"/>
      <path d="m7 27 33 23 33-22M8 62l24-17m16 0 24 18M26 22h28m-28 6h17"/>
      <path stroke-width="1.2" d="m28 60 5-8m0 8 4-7m1 7 4-7m1 7 5-9m0 9 4-7m0 7 3-5m1 5 2-3"/>
    </g>
  </symbol>
  <symbol id="art-gift" viewBox="0 0 80 80">
    <path fill="var(--subject)" d="M13 28h54l-2 39H14Z"/>
    <path fill="var(--subject)" d="M8 24h64v12H8Zm31 0C4 24 21-9 39 24c21-34 35-3 0 0Z"/>
    <path d="M34 24v43m11-43v43"/>
    <path stroke-width="1.2" d="m47 52 7-13m-7 20 11-20M49 64l14-25M54 64l9-17m-4 17 4-9"/>
  </symbol>
  <symbol id="i-arrow" viewBox="0 0 24 24"><path d="M5 19 19 5M6 5h13v13"/></symbol>
  <symbol id="i-down" viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></symbol>
  <symbol id="i-up" viewBox="0 0 24 24"><path d="M12 20V4m-7 7 7-7 7 7"/></symbol>
  <symbol id="i-search" viewBox="0 0 24 24"><circle cx="10.5" cy="10.5" r="7.5"/><path d="m16 16 5 5"/></symbol>
  <symbol id="i-clear" viewBox="0 0 24 24"><path d="m6 6 12 12m0-12L6 18"/></symbol>
  <symbol id="i-grid" viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></symbol>
  <symbol id="i-list" viewBox="0 0 24 24"><path d="M8 5h13M8 12h13M8 19h13M3 5h.5M3 12h.5M3 19h.5"/></symbol>
</defs>
</svg>
<header class="wrap">
  <div class="mast">
    <div class="name">
      <svg class="brand" viewBox="0 0 54 54" aria-hidden="true">
        <circle cx="29" cy="29" r="24" stroke="none" fill="var(--butter)"/>
        <circle cx="26" cy="26" r="24"/>
        <path d="M16 24q-12-6-8 1 2 4 8 3 0 13 10 13t10-14q8 0 8-5-1-3-9 1" fill="currentColor"/>
        <path d="M14 21q-5-6 2-8 1-6 8-3 6-6 9 1 7-1 6 6 6 7-3 8-4 4-9 0-7 5-10 0-6 1-3-4Z" fill="var(--sheet)"/>
        <path stroke="var(--paper)" d="M21 30h1m8 0h1m-7 5q2 2 4 0"/>
      </svg>
      <div>
        <span class="updated label">更新于 ''' + updated + '''</span>
        <h1>咩咩小报</h1>
      </div>
    </div>
    <div class="status">
      <span class="total">共 <b>''' + str(data["total"]) + '''</b> 条情报</span>
      <span class="sync label">每15分钟自动更新</span>
      <button type="button" id="refresh" aria-label="刷新情报" title="检查已发布的最新情报">
        <svg class="icon" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M20.5 4v6h-6m-11 10v-6h6M20 10a8.25 8.25 0 0 0-15.8-1M4 14a8.25 8.25 0 0 0 15.8 1"/>
        </svg><span>刷新</span>
      </button>
    </div>
    <div class="search" role="search">
      <svg class="icon" aria-hidden="true"><use href="#i-search"/></svg>
      <input id="q" type="search" placeholder="搜索标题、摘要或来源" aria-label="搜索标题、摘要或来源" aria-keyshortcuts="/" autocomplete="off">
      <kbd aria-hidden="true">/</kbd>
      <button id="clear" aria-label="清空搜索" hidden><svg class="icon" aria-hidden="true"><use href="#i-clear"/></svg></button>
    </div>
    <div class="languages" role="group" aria-label="阅读语言">
      <svg class="icon" aria-hidden="true" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><ellipse cx="12" cy="12" rx="4.5" ry="10"/><path d="M2 12h20"/></svg>
      <button lang="zh-CN" data-lang="zh" aria-pressed="true">中文</button>
      <button lang="en" data-lang="en" aria-pressed="false">English</button>
    </div>
  </div>
  <div class="lead" hidden>
    <svg class="scene" viewBox="0 0 450 180" aria-hidden="true">
  <defs>
    <path id="spark" d="M-6 0H6M0-7V7m-4-11 8 8m-8 0 8-8"/>
    <g id="coin">
      <path fill="var(--paper)" d="M-30 0v8c0 11 60 11 60 0V0Z"/>
      <ellipse rx="30" ry="8" fill="var(--paper)"/>
      <path stroke-width="1" d="m2 15 3-7m1 7 3-7m1 7 3-8m1 7 3-7m1 7 3-8m1 7 3-8m1 6 3-7"/>
    </g>
    <path id="voucher" d="M-64-36h128v24c-17 0-17 24 0 24v24H-64V12c17 0 17-24 0-24Z"/>
  </defs>
  <path d="M5 139q172-3 438 0M29 145q84 2 190 0m46 0q78 2 152 0M43 160l366-1"/>
  <path stroke-width="1" d="M35 139l-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20m20-20-12 20"/>
  <use href="#spark" x="46" y="64"/><use href="#spark" x="208" y="26"/>
  <use href="#spark" transform="translate(392 50) scale(1.2)"/>
  <path stroke-width="3" d="M58 53h.2m1 11h.1m8-8h.2M381 34h.1m-11 5h.2M136 27h.1m-11 3h.1"/>
  <!-- 趴在桌沿的绵羊 -->
  <path fill="var(--sheet)" d="M216 134Q197 116 215 99Q201 77 225 70Q219 48 241 44Q235 21 259 23Q272 2 291 19Q312 0 324 22Q348 13 350 39Q374 39 369 62Q395 71 379 92Q399 112 375 122Q370 146 346 135Z"/>
  <path stroke-width="1.1" d="m317 135 13-23m-8 23 14-25m-8 26 15-26m-9 25 14-25m-8 26 15-26m-9 24 16-26m-9 26 15-27m-9 28 15-27m-8 25 10-18m-4 9 8-14"/>
  <path fill="currentColor" d="M249 60q-43-21-35 0 6 14 34 13 3 39 41 38 34 0 40-38c50-2 47-36-1-15Q284 44 249 60Z"/>
  <path fill="var(--sheet)" d="M240 52q-12 11 4 17 9 10 19-1 15 13 25-2 14 14 24 1 15 11 22-2 12-5 3-16"/>
  <path d="M264 45q1 7 10 3m21-17q5 7 12 1m47 53 4-6m2 10 3-5"/>
  <g stroke="var(--paper)" stroke-width="1.5">
    <ellipse cx="274" cy="82" rx="5.5" ry="3" fill="var(--paper)"/>
    <ellipse cx="303" cy="82" rx="5.5" ry="3" fill="var(--paper)"/>
    <path d="M283 93q5 5 10 0m-5 3v4m-6-1q4 5 6 1 4 4 7 0"/>
  </g>
  <path stroke-width="3.5" d="M272 81v2m29-2v2"/>
  <path fill="currentColor" d="M314 121q-22 17-9 24 15 7 32-18m-90-14q-25 21-16 30 13 9 31-15"/>
  <g transform="translate(159 87) rotate(-17)">
    <use href="#voucher" fill="var(--paper)" stroke="none"/>
    <use href="#voucher" fill="var(--butter)" transform="translate(4 3)" stroke="none"/>
    <use href="#voucher"/>
    <path stroke-dasharray="5 5" d="M28-35v70"/>
    <path d="M-34 19 4-19" stroke-width="4"/>
    <circle cx="-30" cy="-13" r="8"/><circle cx="0" cy="13" r="8"/>
    <path stroke-width="1.1" d="M35-23h21m-21 5h15m-15 5h9m-10 30 6-11m-6 19L44 7m-8 24L48 9m-6 22 10-18m-5 18 9-16m-4 16 8-14m-3 14 3-6"/>
  </g>
  <use href="#coin" x="72" y="123"/><use href="#coin" x="67" y="114"/><use href="#coin" x="71" y="105"/>
  <use href="#coin" x="383" y="123"/><use href="#coin" x="378" y="114"/>
  <path d="M49 105q20-12 49-2-4 8-24 9-16 0-25-7m305 8q19-9 48-2-5 8-23 9-15 0-25-7" fill="var(--butter)" stroke="none"/>
  <path d="m149 13 5 15m-23 12-12-6m55-20-3 11" stroke-width="2.3"/>
</svg>

  </div>
</header>
<nav class="filters" aria-label="分类筛选">
  <div class="wrap chips">
    <button class="chip" aria-pressed="true" data-cat="">全部</button>
    ''' + chips + '''
  </div>
</nav>
<main class="wrap">
  <div class="toolbar">
    <h2 id="feeds">
      <button class="feed" id="focus" aria-pressed="false" aria-controls="list">
        <svg class="icon" aria-hidden="true" viewBox="0 0 24 24">
          <path fill="var(--butter)" stroke="none" transform="translate(2 1.6)" d="m11 2 3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1Z"/>
          <path d="m11 2 3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1Z"/>
        </svg><span>重点关注</span>
      </button>
      <button class="feed" id="latest" aria-pressed="true" aria-controls="list">最新情报</button>
      <button class="feed" id="saved" aria-pressed="false" aria-controls="list">
        <svg class="icon" aria-hidden="true"><use href="#i-bookmark"/></svg><span>我的收藏</span>
      </button>
      <span id="count" role="status"></span>
    </h2>
    <div class="views" role="group" aria-label="显示方式">
      <button class="view" aria-label="网格视图" title="网格视图" aria-pressed="true"><svg class="icon" aria-hidden="true"><use href="#i-grid"/></svg></button>
      <button class="view" aria-label="列表视图" title="列表视图" aria-pressed="false"><svg class="icon" aria-hidden="true"><use href="#i-list"/></svg></button>
    </div>
  </div>
  <p id="focus-note" hidden></p>
  <div id="sync-box" hidden>
    <span id="sync-state" role="status"></span>
    <div><button id="sync-login"></button><button id="sync-copy" hidden></button>
      <button id="sync-resend" hidden></button><button id="sync-retry" hidden></button><button id="sync-out" hidden></button></div>
  </div>
  <div id="saved-tools" hidden>
    <span id="saved-note"></span>
    <div><button id="export"></button><button id="import"></button></div>
    <input type="file" id="backup" accept=".json,application/json" hidden>
  </div>
  <div id="list">
''' + cards + '''
  </div>
  <div class="empty" hidden>
    <svg class="icon" aria-hidden="true"><use href="#i-search"/></svg>
    <p>没有匹配的情报，换个关键词或分类试试</p>
    <button id="reset">清除筛选</button>
  </div>
</main>
<p class="wrap translation-note"></p>
<footer class="wrap">自动聚合公开 RSS，未经人工核实，领取条件以官方页面为准；<wbr>绑卡、实名、自动续费等请自行判断，本站不代领、不收集个人信息。</footer>
<dialog id="auth-dialog" aria-labelledby="auth-title">
  <button id="auth-close" type="button" aria-label="关闭"><svg class="icon" aria-hidden="true"><use href="#i-clear"/></svg></button>
  <h2 id="auth-title"></h2>
  <p id="auth-info"></p>
  <form id="auth-form" method="dialog">
    <fieldset id="auth-fields">
      <label><span id="email-label"></span><input id="auth-email" type="email" autocomplete="username" required maxlength="254"></label>
      <label id="auth-secret"><span id="password-label"></span><input id="auth-password" type="password" autocomplete="current-password" required maxlength="256"></label>
      <button type="submit" id="auth-submit"></button>
      <div class="auth-actions"><button type="button" id="auth-mode"></button><button type="button" id="auth-forgot"></button></div>
    </fieldset>
  </form>
  <p id="auth-msg" role="status"></p>
  <p id="auth-notice"></p>
</dialog>
<template id="save-button">
  <button class="save" type="button" aria-pressed="false">
    <svg class="icon" aria-hidden="true"><use href="#i-bookmark"/></svg><span>收藏</span>
  </button>
</template>
<template id="saved-card">''' + card(None, 1) + '''</template>
<div id="refresh-status" role="status" aria-live="polite" aria-atomic="true"></div>
<button id="top" aria-label="返回顶部" title="返回顶部" hidden><svg class="icon" aria-hidden="true"><use href="#i-up"/></svg></button>
''' + MARKER + payload + '''</script>
<script>
const $ = selector => document.querySelector(selector);
const search = $('#q');
const chips = [...document.querySelectorAll('.chip')];
const localeKey = 'yangmao.readingLanguage';
let language = 'zh', category = '', feed = 'latest';
// 先看时效性强、门槛低的情报，同一优先级保持原时间顺序。
const reasons = {
  soon: ['即将截止', 'Ending soon'],
  deadline: ['年底截止', 'Year-end deadline'],
  limited: ['限时免费', 'Limited-time free'],
  nocard: ['免绑卡', 'No card required'],
  direct: ['低门槛', 'Low barrier'],
  claim: ['免费领取', 'Free to claim'],
  permanent: ['长期免费', 'Ongoing free tier'],
  quota: ['免费额度', 'Free credits'],
  giveaway: ['免费赠送', 'Giveaway']
};
try { if (localStorage.getItem(localeKey) === 'en') language = 'en' } catch {}
const t = (zh, en) => language === 'zh' ? zh : en;
const categories = {
  '': 'All', '立减金/红包': 'Cashback', 'API/Token': 'API/Tokens',
  'AI会员': 'AI plans', '服务器/云电脑': 'Cloud servers', '域名/托管': 'Domains',
  '免费游戏': 'Free games', '正版软件': 'Software', '平台会员': 'Memberships',
  '优惠/兑换码': 'Promo codes'
};
const sources = {
  'GitHub 搜索':'GitHub Search', '省省吧·全部优惠':'Shengshengba · All deals',
  '省省吧·AI大模型':'Shengshengba · AI', '云天明出海':'Yun Tianming',
  'WorthIt 出海羊毛周刊':'WorthIt Weekly', 'もくもくもこブログ':'Mokumokumoko'
};
// 只保存可回查的文本字段，导入和回显都不解析用户提供的 HTML。
const savedKey = 'miemie.bookmarks.v1';
const keyOf = data => data.link || JSON.stringify([data.source, data.original[0]]);
function readSaved(raw) {
  const data = JSON.parse(raw);
  if (data.version !== 1 || !Array.isArray(data.items)) throw Error('Invalid backup');
  const records = new Map();
  for (const row of data.items) {
    const {link, category, date, savedAt, original, source, localized} = row;
    if (![link, date, source, category].every(v => typeof v === 'string') ||
        !category || !Object.hasOwn(categories, category) ||
        (link && !['https:', 'http:'].includes(new URL(link).protocol)) ||
        (date && !Number.isFinite(Date.parse(date))) ||
        !Number.isFinite(new Date(savedAt).getTime()) || typeof savedAt !== 'number' ||
        !Array.isArray(original) || original.length !== 2 || !original.every(v => typeof v === 'string') ||
        !Array.isArray(localized) || localized.length !== 2 ||
        !localized.every(pair => Array.isArray(pair) && pair.length <= 2 &&
          pair.every(v => v === null || typeof v === 'string'))) throw Error('Invalid record');
    records.set(keyOf(row), {link, category, date, savedAt, original, source, localized});
  }
  return records;
}
function loadSaved() {
  const raw = localStorage.getItem(savedKey);
  return raw === null ? new Map() : readSaved(raw);
}
function serialize(records) {
  return JSON.stringify({version: 1, items: [...records.values()]});
}
let saved = new Map(), storageError = false, savedEntries = [];
try { saved = loadSaved() } catch { storageError = true }

function makeEntry(card, data) {
  const title = card.querySelector('.title');
  const summary = card.querySelector('.summary');
  const source = card.querySelector('.source');
  const {original, localized} = data;
  const sourceNames = [data.source, Object.hasOwn(sources, data.source) ? sources[data.source] : data.source];
  const text = [...original, ...localized.flat(), ...sourceNames].join(' ').toLowerCase();
  const button = $('#save-button').content.firstElementChild.cloneNode(true);
  card.querySelector('.reading-tools').append(button);
  const entry = {card, title, summary, original, localized, source, sourceNames, text,
    data, key:keyOf(data), button, showOriginal:false};
  button.onclick = () => toggleSaved(entry);
  return entry;
}
function readEntries(root) {
  const dictionary = new Map(Object.entries(JSON.parse(root.querySelector('#reading-v1').textContent)));
  const cards = [...root.querySelectorAll('#list > article')];
  const copy = cards[0]?.cloneNode(true);
  const entries = cards.map(card => {
    const original = [card.querySelector('.title').textContent, card.querySelector('.summary')?.textContent || ''];
    return makeEntry(card, {
      original, localized: original.map(text => dictionary.get(text) || []),
      link: card.querySelector('a')?.href || '', category: card.dataset.cat,
      source: card.querySelector('.source').textContent, date: card.querySelector('time')?.dateTime || ''
    });
  });
  const headline = copy ? makeEntry(copy, entries[0].data) : null;
  return {entries, headline};
}
let {entries, headline} = readEntries(document);
const allCards = () => [...(headline ? [headline] : []), ...entries, ...savedEntries];
function setSavedButton({button, key}) {
  const active = saved.has(key);
  button.setAttribute('aria-pressed', active);
  button.querySelector('span').textContent = active ? t('已收藏', 'Saved') : t('收藏', 'Save');
  button.title = active ? t('取消收藏', 'Remove from saved') : t('收藏这条情报', 'Save this deal');
  button.setAttribute('aria-label', button.title);
  const ribbon = button.closest('article').querySelector('.ribbon');
  if (ribbon) ribbon.querySelector('path').setAttribute('fill', active ? 'var(--butter)' : 'var(--sheet)');
}
const savedIcons = ''' + json.dumps(icons, ensure_ascii=False) + ''';
const savedColors = ''' + json.dumps(grounds) + ''';
function savedCard(data, index) {
  const card = $('#saved-card').content.firstElementChild.cloneNode(true);
  card.dataset.cat = data.category;
  const a = card.querySelector('a');
  if (data.link) a.href = data.link;
  else a.replaceWith(a.querySelector('.title'));
  if (!data.original[1]) {
    card.querySelector('.summary').remove();
    card.querySelector('.more').remove();
  }
  if (data.date) {
    const time = document.createElement('time');
    time.dateTime = data.date;
    time.textContent = data.date.slice(0, 16).replaceAll('-', '/').replace('T', ' ');
    card.querySelector('.unknown-date').replaceWith(time);
  }
  card.querySelector('.serial').textContent = 'No. ' + String(index + 1).padStart(2, '0');
  const plate = card.querySelector('.plate');
  const color = savedColors[index % savedColors.length];
  plate.classList.toggle('dark', color === 'dark');
  plate.style.setProperty('--ground', 'var(--plate-' + color + ')');
  plate.querySelector('.sketch use').setAttribute('href', '#art-' + (savedIcons[data.category] || 'book'));
  const entry = makeEntry(card, data);
  renderEntry(entry);
  bindCard(entry);
  return entry;
}
// 登录前只使用原有本地收藏。云端记录按账号隔离，不写入共用的本地收藏。
const cloudConfig = {
  apiKey:'AIzaSyCh3aGXz-jNYKklAGa0HN_r0cG-ORxtlkw',
  authDomain:'miemie-news.firebaseapp.com',
  projectId:'miemie-news',
  appId:'1:877538206896:web:725ca1a2d7d0e79e1ac775'
};
const cloudEnabled = location.protocol === 'https:';
const remembered = 'miemie.sync.v1';
let cloud = null, loadingCloud = false, sdk, signedUser = null, syncFailure = false;
function renderCloud() {
  $('#sync-box').hidden = !cloudEnabled || feed !== 'saved';
  if (!cloudEnabled) return;
  $('#sync-login').hidden = !!signedUser;
  $('#sync-login').disabled = loadingCloud;
  $('#sync-login').textContent = loadingCloud ? t('正在连接…','Connecting…') : t('登录同步收藏','Sign in to sync');
  $('#sync-out').hidden = !signedUser;
  $('#sync-out').textContent = t('退出登录','Sign out');
  const verifying = signedUser && !signedUser.emailVerified;
  $('#sync-resend').hidden = !verifying;
  $('#sync-resend').textContent = t('重发验证邮件','Resend email');
  $('#sync-retry').hidden = !verifying && !syncFailure;
  $('#sync-retry').disabled = loadingCloud;
  $('#sync-retry').textContent = verifying ? t('我已验证','I verified my email') : t('重新连接','Retry');
  $('#sync-copy').hidden = !cloud?.ready;
  $('#sync-copy').textContent = t('合并本机收藏','Merge local saves');
  const identity = signedUser?.email || '';
  const state = loadingCloud && !signedUser ? t('正在连接云端…','Connecting…')
    : syncFailure ? t('连接失败，当前显示本机记录，请重试。','Connection failed. Showing local saves. Please retry.')
    : !signedUser ? t('登录后可跨设备查看收藏。本机记录需确认后才会上传。','Sign in to sync across devices. Local saves stay here until you merge them.')
    : verifying ? t('请在邮箱中点击验证链接，再点「我已验证」。', 'Open the email link, then confirm here.')
    : !cloud?.ready ? t('正在读取云端收藏，暂时显示本机记录。','Loading cloud saves. Showing local deals for now.')
    : cloud.sending ? t('正在同步，请暂时不要关闭页面。','Syncing. Keep this tab open.')
    : cloud.offline ? t('已离线，等待重新连接。','Offline. Waiting for connection.')
    : t('云端已同步','Synced');
  $('#sync-state').textContent = [identity,state].filter(Boolean).join(' · ');
  $('#saved-note').hidden = !!signedUser && signedUser.emailVerified;
  $('#sync-out').disabled = !!cloud?.sending;
  $('#sync-copy').disabled = !!cloud?.sending || !!cloud?.offline;
}
function loadDevice() {
  saved = new Map();
  try { saved = loadSaved(); storageError = false } catch { storageError = true }
  refreshSaved();
}
function followUser(user) {
  cloud?.stop();
  cloud = null;
  signedUser = user;
  syncFailure = false;
  if (user && authDialog.open) authDialog.close();
  refreshStatus.textContent = '';
  loadDevice();
  if (!user?.emailVerified) return;
  const {db, fs} = sdk;
  const collection = fs.collection(db, 'users', user.uid, 'bookmarks');
  const session = cloud = {collection, ready:false, offline:true, sending:false, stop:()=>{}};
  const timeout = setTimeout(()=>{ if (!session.ready) unavailable() }, 20000);
  function unavailable() {
    if (cloud !== session) return;
    session.stop();
    cloud = null;
    syncFailure = true;
    loadDevice();
  }
  const unsubscribe = fs.onSnapshot(collection, {includeMetadataChanges:true}, snap => {
    if (cloud !== session) return;
    session.offline = snap.metadata.fromCache;
    if (snap.metadata.fromCache || snap.metadata.hasPendingWrites) {
      renderCloud();
      return;
    }
    try {
      const next = new Map();
      for (const doc of snap.docs) {
        const records = readSaved(doc.data().payload);
        if (records.size !== 1) throw Error('Invalid bookmark');
        for (const [k,row] of records) next.set(k,row);
      }
      const changed = !session.ready || serialize(next) !== serialize(saved);
      clearTimeout(timeout);
      session.ready = true;
      saved = next;
      if (changed) refreshSaved();
      else renderCloud();
    } catch { unavailable() }
  }, unavailable);
  session.stop = () => {clearTimeout(timeout); unsubscribe()};
  renderCloud();
}
let authMode = 'login', sdkReady;
function authMessage(text='') {
  $('#auth-msg').textContent = text;
}
function authModeChange(mode) {
  authMode = mode;
  const join = mode === 'register', reset = mode === 'reset';
  $('#auth-title').textContent = reset ? t('找回密码','Reset password') : join ? t('注册小报账号','Create an account') : t('登录同步收藏','Sign in to sync');
  $('#auth-info').textContent = reset ? t('输入注册邮箱，查收重置密码邮件。','Enter your account email for a reset link.')
    : join ? t('请设置小报专用密码。注册后，请到邮箱点击验证链接。','Choose a separate password. Verify your email after registering.')
    : t('在其他设备登录同一账号，即可查看收藏。','Sign in on your other devices to view saved deals.');
  $('#email-label').textContent = t('邮箱','Email');
  $('#password-label').textContent = join ? t('小报密码（至少 8 位）','Password (8+ characters)') : t('小报密码','Password');
  $('#auth-secret').hidden = reset;
  $('#auth-password').disabled = reset;
  $('#auth-password').autocomplete = join ? 'new-password' : 'current-password';
  $('#auth-password').minLength = join ? 8 : 1;
  $('#auth-password').value = '';
  $('#auth-close').setAttribute('aria-label',t('关闭','Close'));
  $('#auth-submit').textContent = reset ? t('发送重置邮件','Send reset email') : join ? t('注册并发送验证邮件','Register and verify') : t('登录','Sign in');
  $('#auth-mode').textContent = mode === 'login' ? t('首次使用？注册账号','Create account') : t('返回登录','Back to sign in');
  $('#auth-forgot').hidden = mode !== 'login';
  $('#auth-forgot').textContent = t('忘记密码？','Forgot password?');
  $('#auth-notice').textContent = t('Firebase 使用邮箱验证身份。验证后新增收藏保存到云端，旧收藏需手动合并。','Firebase handles sign-in. New saves sync after login. Previous local saves can be merged separately.');
  authMessage();
}
async function initCloud() {
  if (!sdkReady) sdkReady = (async()=>{
    const base = 'https://www.gstatic.com/firebasejs/13.5.1/firebase-';
    const [appApi,authApi,fs] = await Promise.all(['app','auth','firestore'].map(m=>import(base+m+'.js')));
    const app = appApi.getApps().find(a=>a.name==='miemie') || appApi.initializeApp(cloudConfig,'miemie');
    const auth = authApi.getAuth(app);
    const db = fs.getFirestore(app);
    sdk = {auth,authApi,fs,db};
    await auth.authStateReady();
    authApi.onAuthStateChanged(auth, user=>{
      try {
        if (user) localStorage.setItem(remembered,'yes');
        else localStorage.removeItem(remembered);
      } catch {}
      if (user || signedUser) followUser(user);
    });
  })().catch(e=>{sdkReady=null;throw e});
  await sdkReady;
  sdk.auth.languageCode = language === 'zh' ? 'zh-CN' : 'en';
}
function describeError(error) {
  switch(error.code) {
    case 'auth/invalid-email': return t('请检查邮箱格式。','Check your email address.');
    case 'auth/invalid-credential': case 'auth/invalid-login-credentials':
    case 'auth/wrong-password': case 'auth/user-not-found': return t('邮箱或密码有误，请重新输入。','Check your email and password.');
    case 'auth/email-already-in-use': return t('请尝试登录或找回密码。','Try signing in or resetting your password.');
    case 'auth/weak-password': case 'auth/password-does-not-meet-requirements': return t('请换一个更长的密码。','Try a longer password.');
    case 'auth/too-many-requests': case 'auth/quota-exceeded': return t('已达到请求上限，请稍后重试。','Request limit reached. Try again later.');
    default: return t('暂时无法连接，请检查网络后重试。','Could not connect. Check your network and retry.');
  }
}
const authDialog = $('#auth-dialog');
$('#sync-login').onclick = () => {
  authModeChange('login');
  authDialog.showModal();
  $('#auth-email').focus();
};
$('#auth-close').onclick = ()=>authDialog.close();
authDialog.onclose = ()=>$('#auth-form').reset();
$('#auth-mode').onclick = ()=>authModeChange(authMode==='login'?'register':'login');
$('#auth-forgot').onclick = ()=>authModeChange('reset');
$('#auth-form').onsubmit = async event=>{
  event.preventDefault();
  if (loadingCloud) return;
  const email = $('#auth-email').value.trim(), password = $('#auth-password').value;
  const mode = authMode;
  loadingCloud = true;
  $('#auth-fields').disabled = true;
  authMessage(t('正在连接…','Connecting…'));
  try {
    await initCloud();
    if (!authDialog.open) return;
    const {auth, authApi} = sdk;
    if (mode==='reset') {
      await authApi.sendPasswordResetEmail(auth,email);
      authModeChange('login');
      authMessage(t('如果该邮箱已注册，请查收重置邮件。','If this account exists, check your email for a reset link.'));
      return;
    }
    const method = mode==='register' ? authApi.createUserWithEmailAndPassword : authApi.signInWithEmailAndPassword;
    const {user} = await method(auth,email,password);
    authDialog.close();
    if (!user.emailVerified && mode==='register') await sendVerification();
  } catch (error) {
    if (authDialog.open) authMessage(describeError(error));
  } finally {
    loadingCloud=false;
    $('#auth-fields').disabled=false;
    renderCloud();
  }
};
async function sendVerification() {
  if (!signedUser || signedUser.emailVerified) return;
  $('#sync-resend').disabled=true;
  try {
    await initCloud();
    await sdk.authApi.sendEmailVerification(signedUser);
    announce(t('验证邮件已发送，请查收。','Verification email sent.'));
  } catch(error) { announce(describeError(error)) }
  finally {$('#sync-resend').disabled=false}
}
$('#sync-resend').onclick = sendVerification;
$('#sync-retry').onclick = async()=>{
  try {
    await initCloud();
    const user = sdk.auth.currentUser;
    if (!user) {followUser(null);return}
    await user.reload();
    if (!user.emailVerified) return announce(t('请先点邮件里的验证链接。','Open the verification link in your email first.'));
    await user.getIdToken(true);
    if (sdk.auth.currentUser === user) followUser(user);
  } catch(error) { announce(describeError(error)) }
};
async function resumeSync() {
  loadingCloud = true;
  renderCloud();
  try { await initCloud() } catch { syncFailure=true }
  finally { loadingCloud=false;renderCloud() }
}
$('#sync-out').onclick = async () => {
  if (!sdk || cloud?.sending) return;
  try {
    await sdk.authApi.signOut(sdk.auth);
    try { localStorage.removeItem(remembered) } catch {}
  } catch { announce(t('退出失败，请重试。','Could not sign out. Try again.')) }
};
async function writeCloud(change, session) {
  if (session !== cloud || !session.ready || session.offline || session.sending || !navigator.onLine) {
    announce(t('同步尚未就绪，未更改收藏，请稍后重试。','Sync unavailable. No changes made. Try again later.'));
    return false;
  }
  const before = saved, next = new Map(before);
  change(next);
  const keys = [...new Set([...before.keys(), ...next.keys()])].filter(k=>before.get(k)!==next.get(k));
  if (!keys.length) return true;
  session.sending = true;
  renderCloud();
  const {fs, db} = sdk;
  try {
    // 每个链接单独存储，避免另一台设备新增的收藏被整份覆盖。
    for (let i=0; i<keys.length; i+=100) {
      const batch = fs.writeBatch(db);
      let size = 0;
      for (const key of keys.slice(i,i+100)) {
        const hash = await crypto.subtle.digest('SHA-256',new TextEncoder().encode(key));
        const id = [...new Uint8Array(hash)].map(n=>n.toString(16).padStart(2,'0')).join('');
        const ref = fs.doc(session.collection,id);
        if (next.has(key)) {
          const payload = serialize(new Map([[key,next.get(key)]]));
          size += new TextEncoder().encode(payload).length;
          if (payload.length > 100000 || size > 8000000) throw Error('Oversize');
          batch.set(ref,{payload});
        } else batch.delete(ref);
      }
      if (session !== cloud || signedUser?.uid !== sdk.auth.currentUser?.uid) return false;
      await batch.commit();
    }
    return session === cloud;
  } catch {
    if (session === cloud) announce(t('同步未完成，请检查网络或额度后重试。本机备份未更改。','Sync incomplete. Check your connection or quota. Local saves are unchanged.'));
    return false;
  } finally { session.sending = false; renderCloud() }
}
$('#sync-copy').onclick = async () => {
  if (!cloud?.ready) return;
  let local;
  try { local = loadSaved() } catch {
    announce(t('无法读取本机收藏。','Cannot read local saves.'));
    return;
  }
  const added = [...local].filter(([k])=>!saved.has(k));
  if (!added.length) return announce(t('没有需要合并的本机收藏。','No new local saves to merge.'));
  if (!confirm(t('将 '+added.length+' 条本机收藏的标题、摘要、译文、来源、日期和链接上传到 '+signedUser.email+' 的云端收藏？本机原记录会保留。',
    'Upload '+added.length+' local deals, including titles, summaries, translations, sources, dates and links, to '+signedUser.email+'? Local copies will be kept.'))) return;
  if (await writeCloud(next=>added.forEach(([k,row])=>next.set(k,row)),cloud)) announce(t('本机收藏已合并。','Local saves merged.'));
};
window.addEventListener('beforeunload', event => {
  if (cloud?.sending) {event.preventDefault();event.returnValue = true}
});
function updateSavedTools() {
  renderCloud();
  $('#saved-note').textContent = storageError
    ? t('无法读取收藏，请检查浏览器的存储设置。', 'Cannot read saved deals. Check browser storage settings.')
    : t('当前为本机收藏，清除浏览器数据前请先导出。',
        'Newest saves first. Export before switching devices or clearing this browser.');
  $('#export').disabled = !saved.size;
}
function refreshSaved() {
  updateSavedTools();
  for (const entry of allCards()) setSavedButton(entry);
  if (feed === 'saved') showFeed();
}
async function changeSaved(change) {
  if (cloud?.ready) return writeCloud(change,cloud);
  if (loadingCloud || signedUser?.emailVerified) {
    announce(t('云端尚未就绪，请稍后重试或退出后使用本机收藏。','Sync is not ready. Retry or sign out to use local saves.'));
    return false;
  }
  try {
    const next = loadSaved();
    change(next);
    localStorage.setItem(savedKey, serialize(next));
    saved = next;
  } catch {
    announce(t('收藏未更改，请检查浏览器存储权限和剩余空间。', 'No changes saved. Check browser storage access and space.'));
    return false;
  }
  storageError = false;
  refreshSaved();
  return true;
}
async function toggleSaved({key, data}) {
  const account = cloud?.ready ? cloud : null;
  const previous = saved.get(key);
  if (previous) {
    if (await changeSaved(next => next.delete(key))) {
      announce(t('已取消收藏', 'Removed from saved'), true, async () => {
        if (account !== (cloud?.ready ? cloud : null)) return;
        if (await changeSaved(next => next.set(key, previous))) announce(t('已恢复收藏', 'Restored'));
      });
    }
  } else if (await changeSaved(next => next.set(key, {...data, savedAt:Date.now()}))) {
    announce(t('已加入「我的收藏」', 'Added to Saved'));
  }
}
window.addEventListener('storage', event => {
  if (event.key === remembered && event.newValue === 'yes' && cloudEnabled && !sdk) resumeSync();
  if (cloud?.ready) return;
  if (event.key !== savedKey && event.key !== null) return;
  try { saved = loadSaved(); storageError = false } catch { storageError = true }
  refreshSaved();
});
$('#export').onclick = () => {
  const a = document.createElement('a');
  const day = new Date(Date.now() + 8*3600000).toISOString().slice(0,10);
  a.download = 'V1.0-咩咩小报收藏-' + day + '.json';
  a.href = URL.createObjectURL(new Blob([serialize(saved)], {type:'application/json'}));
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
};
$('#import').onclick = () => $('#backup').click();
$('#backup').onchange = async event => {
  const account = cloud?.ready ? cloud : null;
  const file = event.target.files[0];
  event.target.value = '';
  if (!file) return;
  let incoming;
  try {
    if (file.size > 10 * 1024 * 1024) throw Error('Too large');
    incoming = readSaved(await file.text());
  } catch {
    announce(t('导入失败，请选择本站导出的收藏文件。', 'Choose a valid Saved backup from this site.'));
    return;
  }
  let added = 0;
  if (account !== (cloud?.ready ? cloud : null)) return;
  if (account && !confirm(t('将文件中的收藏合并到 '+signedUser.email+' 的云端收藏？', 'Merge file into cloud saves for '+signedUser.email+'?'))) return;
  if (await changeSaved(next => {
    for (const [key, row] of incoming) {
      if (next.has(key)) continue;
      next.set(key, row);
      added++;
    }
  })) announce(t('已导入 ' + added + ' 条新收藏', 'New saves imported: ' + added));
};
function renderEntry(entry) {
  setSavedButton(entry);
  const {card, title, summary, original, localized, source, sourceNames, showOriginal} = entry;
  const index = language === 'zh' ? 0 : 1;
  const translated = localized.map(row => row[index]);
  const fallback = original.some((s, i) => s && !translated[i]);
  const hasTranslation = translated.some((s, i) => s && s !== original[i]);
  const current = original.map((s, i) => showOriginal ? s : translated[i] || s);
  title.textContent = current[0];
  if (summary) summary.textContent = current[1];
  card.querySelector('.tag').textContent = t(card.dataset.cat, categories[card.dataset.cat]);
  if (card.dataset.reason) card.querySelector('.reason').textContent = reasons[card.dataset.reason][index];
  source.textContent = sourceNames[index];
  const undated = card.querySelector('.unknown-date');
  if (undated) undated.textContent = t('日期未知', 'Undated');
  const date = card.querySelector('time');
  if (date) date.title = t('北京时间 ', 'Beijing time ') + date.dateTime.slice(0,16).replaceAll('-', '/').replace('T', ' ');
  const toggle = card.querySelector('.original');
  toggle.hidden = !hasTranslation;
  toggle.setAttribute('aria-pressed', showOriginal);
  toggle.textContent = showOriginal ? t('看译文', 'Translation') : t('看原文', 'Original');
  const note = card.querySelector('.pending');
  note.hidden = !fallback || showOriginal;
  note.textContent = t('未译部分保留原文', 'Some text is untranslated');
  const more = card.querySelector('.more');
  if (more) {
    more.querySelector('span').textContent = summary.classList.contains('open')
      ? t('收起摘要', 'Less') : t('展开摘要', 'More');
  }
}
function applyLanguage() {
  document.documentElement.lang = t('zh-CN', 'en');
  document.title = t('咩咩小报 · 自动聚合', 'Baa Baa News · Aggregated offers');
  $('.updated time').title = t('北京时间', 'Beijing time');
  $('h1').textContent = t('咩咩小报', 'Baa Baa News');
  $('.updated').firstChild.nodeValue = t('更新于 ', 'Updated ');
  $('.total').firstChild.nodeValue = t('共 ', '');
  $('.total').lastChild.nodeValue = t(' 条情报', ' deals');
  const fileCopy = location.protocol === 'file:';
  const label = fileCopy ? t('打开在线版', 'Open live site') : t('刷新情报', 'Refresh deals');
  $('#refresh').setAttribute('aria-label', label);
  $('#refresh').title = fileCopy ? label : t('检查已发布的最新情报', 'Check for newly published deals');
  $('#refresh span').textContent = fileCopy ? t('在线版', 'Online') : t('刷新', 'Refresh');
  $('.sync').textContent = t('每15分钟自动更新', 'Updated every 15 min');
  $('.languages').setAttribute('aria-label', t('阅读语言', 'Reading language'));
  document.querySelectorAll('[data-lang]').forEach(b => b.setAttribute('aria-pressed', b.dataset.lang === language));
  search.placeholder = t('搜索标题、摘要或来源', 'Search deals');
  search.setAttribute('aria-label', t('搜索标题、摘要或来源', 'Search titles, summaries or sources'));
  $('#clear').setAttribute('aria-label', t('清空搜索', 'Clear search'));
  $('.filters').setAttribute('aria-label', t('分类筛选', 'Categories'));
  $('.views').setAttribute('aria-label', t('显示方式', 'Layout'));
  chips.forEach(chip => {
    chip.textContent = t(chip.dataset.cat || '全部', categories[chip.dataset.cat]);
    chip.dataset.label = chip.textContent;
  });
  const labels = [t('网格视图', 'Grid view'), t('列表视图', 'List view'), t('返回顶部', 'Back to top')];
  document.querySelectorAll('.view, #top').forEach((b,i) => {
    b.title = labels[i];
    b.setAttribute('aria-label', labels[i]);
  });
  $('footer').textContent = t('自动聚合公开 RSS，未经人工核实，领取条件以官方页面为准；绑卡、实名、自动续费等请自行判断，本站不代领、不收集个人信息。',
    'Public RSS feeds are aggregated automatically and have not been verified. Official offer terms apply. Check card linking, identity verification and auto-renewal requirements. This site does not claim offers for you or collect personal information.');
  $('.translation-note').textContent = t('译文仅供参考，金额和领取条件请核对原文。', 'Machine translations may contain errors. Check the original amounts and terms.');
  $('#saved span').textContent = t('我的收藏', 'Saved');
  $('#export').textContent = t('导出收藏', 'Export');
  $('#import').textContent = t('导入收藏', 'Import');
  updateSavedTools();
  $('#latest').textContent = t('最新情报', 'Latest');
  $('#focus span').textContent = t('重点关注', 'Top picks');
  $('#focus-note').textContent = t('从近 7 天的情报中自动筛选，优先展示限时免费和低门槛优惠。有效期以活动页为准。',
    'Selected automatically from the past 7 days. Limited-time and low-barrier offers come first. Check the offer page for expiry dates.');
  allCards().forEach(entry => {
    entry.showOriginal = false;
    renderEntry(entry);
  });
  filter();
  requestAnimationFrame(measureVisible);
}
document.querySelectorAll('[data-lang]').forEach(button => {
  button.onclick = () => {
    if (language === button.dataset.lang) return;
    language = button.dataset.lang;
    try { localStorage.setItem(localeKey, language) } catch {}
    applyLanguage();
  };
});
const priority = Object.keys(reasons);
const getPicks = () => entries.filter(({card}) => card.dataset.reason)
  .sort((a,b) => priority.indexOf(a.card.dataset.reason) - priority.indexOf(b.card.dataset.reason));
let picks = getPicks();
const currentEntries = () => feed === 'saved' ? savedEntries : feed === 'focus' ? picks : entries;
function showFeed() {
  for (const button of document.querySelectorAll('.feed')) button.setAttribute('aria-pressed', button.id === feed);
  $('#focus-note').hidden = feed !== 'focus';
  $('#saved-tools').hidden = feed !== 'saved';
  renderCloud();
  for (const entry of savedEntries) if (entry.summary) observer.unobserve(entry.summary);
  savedEntries = feed === 'saved'
    ? [...saved.values()].sort((a,b) => b.savedAt - a.savedAt).map(savedCard) : [];
  $('#list').replaceChildren(...currentEntries().map(entry => entry.card));
  for (const {card} of picks) card.querySelector('.reason').hidden = feed !== 'focus';
  filter();
  requestAnimationFrame(measureVisible);
}
function switchFeed(next) {
  if (feed === next) return;
  feed = next;
  showFeed();
}
for (const button of document.querySelectorAll('.feed')) button.onclick = () => switchFeed(button.id);
function filter() {
  const query = search.value.trim().toLowerCase();
  // 默认列表省去已展示的头条，搜索、分类或重点列表仍能命中这条情报。
  if (feed === 'latest' && headline) {
    const first = entries[0].card;
    if (!category && !query) first.remove();
    else if (!first.isConnected) $('#list').prepend(first);
  }
  let count = 0;
  for (const {card, text} of currentEntries()) {
    const match = (!category || category === card.dataset.cat) && text.includes(query);
    card.hidden = !match;
    if (match) count++;
  }
  $('#count').textContent = category || query || feed !== 'latest' ? count + t(' 条', count === 1 ? ' result' : ' results') : '';
  if (!count) {
    const focused = feed === 'focus';
    const noPicks = focused && !picks.length;
    const noSaved = feed === 'saved' && !saved.size;
    $('.empty p').textContent = noSaved ? t('还没有收藏。点卡片上的「收藏」，以后就能在这里找到。', 'Tap Save on a deal to find it here later.')
      : feed === 'saved' ? t('没有符合当前筛选条件的收藏', 'No saved deals match your filters.')
      : !entries.length ? t('暂时没有情报，请稍后再来', 'No deals yet. Please check back later.')
      : noPicks ? t('近 7 天暂无重点情报', 'No top picks in the past 7 days.')
      : focused ? t('没有符合当前筛选条件的重点情报', 'No top picks match your filters.')
      : t('没有匹配的情报，换个关键词或分类试试', 'No matches. Try another keyword or category.');
    $('#reset').textContent = noPicks || noSaved ? t('查看最新情报', 'Show latest') : t('清除筛选', 'Clear filters');
    $('#reset').hidden = !entries.length && (!saved.size || feed !== 'saved');
  }
  $('#clear').hidden = !search.value;
  $('kbd').hidden = !!search.value;
  $('.empty').hidden = !!count;
}
function select(button) {
  category = button.dataset.cat;
  chips.forEach(chip => chip.setAttribute('aria-pressed', chip === button));
  const pastHeader = window.scrollY >= $('header').offsetHeight;
  filter();
  if (pastHeader) window.scrollTo(0, $('header').offsetHeight);
}
chips.forEach(button => button.onclick = () => select(button));
search.oninput = filter;
$('#clear').onclick = () => {
  search.value = '';
  search.focus();
  filter();
};
$('#reset').onclick = () => {
  if ((feed === 'focus' && !picks.length) || (feed === 'saved' && !saved.size)) switchFeed('latest');
  search.value = '';
  select(chips[0]);
  window.scrollTo(0, 0);
  search.focus({preventScroll: true});
};
document.addEventListener('keydown', event => {
  if (!authDialog.open && event.key === '/' && event.target !== search && !event.ctrlKey && !event.altKey && !event.metaKey) {
    event.preventDefault();
    window.scrollTo(0, 0);
    search.focus();
  }
});
const views = document.querySelectorAll('.view');
views.forEach((button, index) => button.onclick = () => {
  $('#list').classList.toggle('rows', index === 1);
  views.forEach(view => view.setAttribute('aria-pressed', button === view));
});
const topButton = $('#top');
window.addEventListener('scroll', () => { topButton.hidden = window.scrollY < 550 }, {passive: true});
topButton.onclick = () => { window.scrollTo(0, 0); search.focus({preventScroll: true}) };
// 相同高度的摘要切换语言时也要重测，避免截断后无法展开。
function measure(p) {
  const expanded = p.classList.contains('open');
  p.parentElement.querySelector('.more').hidden = !expanded && p.scrollHeight <= p.clientHeight + 1;
}
function measureVisible() {
  for (const entry of allCards()) if (entry.summary && entry.card.isConnected && !entry.card.hidden) measure(entry.summary);
}
const observer = new ResizeObserver(changes => {
  for (const {target} of changes) measure(target);
});
function bindCards() {
  const lead = $('.lead');
  lead.querySelector('article')?.remove();
  lead.hidden = !headline;
  if (headline) {
    lead.prepend(headline.card);
    const ribbon = headline.card.querySelector('.ribbon');
    if (ribbon) ribbon.onclick = () => headline.button.click();
  }
  allCards().forEach(bindCard);
}
function bindCard(entry) {
  entry.card.querySelector('.original').onclick = () => {
    entry.showOriginal = !entry.showOriginal;
    renderEntry(entry);
    if (entry.summary) measure(entry.summary);
  };
  const p = entry.summary;
  if (!p) return;
  observer.observe(p);
  const button = p.parentElement.querySelector('.more');
  button.onclick = () => {
    const expanded = p.classList.toggle('open');
    button.setAttribute('aria-expanded', expanded);
    button.querySelector('span').textContent = expanded ? t('收起摘要', 'Less') : t('展开摘要', 'More');
  };
}
bindCards();
const refreshButton = $('#refresh');
const refreshStatus = $('#refresh-status');
let messageTimer;
function announce(message, temporary = true, undo = null) {
  clearTimeout(messageTimer);
  refreshStatus.textContent = message;
  if (undo) {
    const button = document.createElement('button');
    button.textContent = t('撤销', 'Undo');
    button.onclick = undo;
    refreshStatus.append(button);
  }
  if (temporary) messageTimer = setTimeout(() => { refreshStatus.textContent = ''; }, undo ? 8000 : 4000);
}
function installSnapshot(page) {
  // 只使用本站生成的情报节点和译文，不执行返回页面中的脚本。
  const time = page.querySelector('.updated time');
  const stamp = Date.parse(time?.dateTime);
  const total = Number(page.querySelector('.total b')?.textContent);
  const cards = page.querySelectorAll('#list > article');
  if (!Number.isFinite(stamp) || !total || total !== cards.length || !page.querySelector('#reading-v1')) {
    throw Error('Incomplete snapshot');
  }
  if (stamp <= Date.parse($('.updated time').dateTime)) {
    announce(t('已是最新情报', 'You’re up to date'));
    return;
  }
  const incoming = readEntries(page);
  const linkOf = entry => entry?.data.link;
  const previous = new Map(entries.map(entry => [linkOf(entry), entry]));
  function restoreReading(entry, old) {
    entry.showOriginal = old?.showOriginal || false;
    if (entry.summary && old?.summary?.classList.contains('open')) {
      entry.summary.classList.add('open');
      entry.card.querySelector('.more').setAttribute('aria-expanded', 'true');
    }
    renderEntry(entry);
  }
  let added = 0;
  for (const entry of incoming.entries) {
    const link = linkOf(entry);
    const old = link && previous.get(link);
    if (!old) added++;
    restoreReading(entry, old);
  }
  restoreReading(incoming.headline, linkOf(incoming.headline) === linkOf(headline) ? headline : null);
  observer.disconnect();
  ({entries, headline} = incoming);
  picks = getPicks();
  if (feed !== 'saved') $('#list').replaceChildren(...currentEntries().map(entry => entry.card));
  for (const {card} of picks) card.querySelector('.reason').hidden = feed !== 'focus';
  $('.total b').textContent = total;
  $('.updated time').dateTime = time.dateTime;
  $('.updated time').textContent = time.textContent;
  bindCards();
  filter();
  requestAnimationFrame(measureVisible);
  announce(added ? t('已更新，新增 ' + added + ' 条情报', added + (added === 1 ? ' new deal' : ' new deals'))
    : t('已更新，暂无新增情报', 'Updated. No new deals.'));
}
refreshButton.onclick = async () => {
  if (refreshButton.disabled) return;
  if (location.protocol === 'file:') {
    window.open('https://18801076708.github.io/yangmao-aggregator/', '_blank', 'noopener,noreferrer');
    return;
  }
  refreshButton.disabled = true;
  refreshButton.setAttribute('aria-busy', 'true');
  announce(t('正在检查最新情报…', 'Checking for new deals…'), false);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15000);
  try {
    const url = new URL(location.pathname, location.origin);
    url.searchParams.set('refresh', Date.now());
    const response = await fetch(url, {cache: 'no-store', mode: 'same-origin', signal: controller.signal});
    if (!response.ok) throw Error('Refresh failed');
    const page = new DOMParser().parseFromString(await response.text(), 'text/html');
    installSnapshot(page);
  } catch {
    announce(t('刷新失败，已保留当前情报，请稍后重试', 'Refresh failed. Current deals kept. Please try again.'));
  } finally {
    clearTimeout(timer);
    refreshButton.disabled = false;
    refreshButton.removeAttribute('aria-busy');
  }
};
applyLanguage();
try { if (cloudEnabled && localStorage.getItem(remembered)==='yes') resumeSync() } catch {}
</script>
</body>
</html>'''


if __name__ == "__main__":
    raise SystemExit(main())
