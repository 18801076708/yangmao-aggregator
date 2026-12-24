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
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    cats = [c for c, _ in CATEGORIES]
    buttons = "".join(
        f'<button class="chip" data-cat="{html.escape(c)}">{html.escape(c)}</button>'
        for c in cats)
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>羊毛情报局 · 自动聚合</title>
<style>
body{{font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;margin:0;background:#f6f6f8;color:#1c1c1e}}
header{{position:sticky;top:0;background:#fff;padding:14px 16px;border-bottom:1px solid #e5e5ea;z-index:9}}
h1{{font-size:20px;margin:0 0 4px}} .meta{{font-size:12px;color:#8e8e93}}
input{{width:100%;box-sizing:border-box;margin-top:10px;padding:10px 12px;border:1px solid #d1d1d6;border-radius:10px;font-size:15px}}
.chips{{display:flex;gap:8px;overflow-x:auto;padding:10px 0 2px;scrollbar-width:none}}
.chip{{flex:0 0 auto;border:1px solid #d1d1d6;background:#fff;border-radius:999px;padding:6px 12px;font-size:13px;cursor:pointer}}
.chip.on{{background:#e03131;color:#fff;border-color:#e03131}}
main{{max-width:760px;margin:0 auto;padding:12px}}
.card{{background:#fff;border-radius:14px;padding:14px 16px;margin-bottom:10px;box-shadow:0 1px 3px rgba(0,0,0,.06)}}
.tag{{display:inline-block;font-size:11px;color:#e03131;background:#fff1f1;border-radius:6px;padding:2px 7px;margin-right:6px}}
.src{{font-size:11px;color:#8e8e93}}
.card a{{color:#1c1c1e;text-decoration:none;font-weight:600;font-size:16px;line-height:1.45;display:block;margin:6px 0 4px}}
.sum{{font-size:13px;color:#555;line-height:1.55}} .date{{font-size:11px;color:#aeaeb2;margin-top:8px}}
footer{{text-align:center;font-size:12px;color:#aeaeb2;padding:20px 16px 32px;line-height:1.7}}
</style></head><body>
<header><h1>🧧 羊毛情报局 · 自动聚合</h1>
<div class="meta" id="meta"></div>
<input id="q" type="search" placeholder="搜索：立减金 / Token / 会员 / 游戏…">
<div class="chips"><button class="chip on" data-cat="">全部</button>{buttons}</div>
</header><main id="list"></main>
<footer>自动聚合公开 RSS，未经人工核实，领取条件以官方页面为准。<br>绑卡、实名、自动续费等请自行判断，本站不代领、不收集个人信息。</footer>
<script>
const DATA = {payload};
let cat = "", q = "";
const fmt = s => s ? new Date(s).toLocaleString("zh-CN", {{month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit"}}) : "";
document.getElementById("meta").textContent =
  `共 ${{DATA.total}} 条 · 更新于 ${{new Date(DATA.generated_at).toLocaleString("zh-CN")}}（每小时自动更新）`;
function render() {{
  const items = DATA.items.filter(i =>
    (!cat || i.category === cat) &&
    (!q || (i.title + i.summary + i.source).toLowerCase().includes(q)));
  document.getElementById("list").innerHTML = items.length ? items.map(i => `
    <article class="card"><span class="tag">${{i.category}}</span><span class="src">${{i.source}}</span>
    <a href="${{i.link}}" target="_blank" rel="noopener noreferrer">${{i.title}}</a>
    <div class="sum">${{i.summary}}</div><div class="date">${{fmt(i.date)}}</div></article>`).join("")
    : '<p style="text-align:center;color:#8e8e93;padding:40px 0">没有匹配的羊毛，换个关键词试试</p>';
}}
document.querySelectorAll(".chip").forEach(b => b.onclick = () => {{
  document.querySelectorAll(".chip").forEach(x => x.classList.remove("on"));
  b.classList.add("on"); cat = b.dataset.cat; render();
}});
document.getElementById("q").oninput = e => {{ q = e.target.value.trim().toLowerCase(); render(); }};
render();
</script></body></html>"""


if __name__ == "__main__":
    raise SystemExit(main())
