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
    # 统一 Token：读 design-tokens.css 内联进 <style>，保持单文件离线可用
    tokens_path = ROOT / "design-tokens.css"
    tokens = tokens_path.read_text(encoding="utf-8") if tokens_path.exists() else ""
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="自动聚合公开 RSS 羊毛信息，每15分钟自动更新，未经人工核实，领取条件以官方页面为准。">
<title>羊毛情报局 · 自动聚合</title>
<style>
{tokens}
*{{box-sizing:border-box}}
html{{-webkit-text-size-adjust:100%}}
body{{margin:0;background:var(--canvas);color:var(--ink);
  font-family:var(--font-ui);font-size:var(--fs-body);line-height:var(--lh-body)}}
.wrap{{max-width:var(--content-max);margin:0 auto;padding:0 var(--margin)}}

/* ---- 页眉：番茄红只用在标题气泡一处，白字只用大字 ---- */
header{{padding:26px 0 6px}}
.hero{{position:relative;display:inline-block;max-width:100%;
  background:linear-gradient(135deg,var(--tomato-lit),var(--tomato) 55%);
  border-radius:19px 14px 16px 14px/14px 18px 14px 17px;
  box-shadow:var(--shadow-bubble);
  padding:18px var(--bubble-padding-hero) 16px;margin-bottom:var(--tail-hero)}}
.hero::after{{content:"";position:absolute;left:34px;bottom:calc(-1 * var(--tail-hero) + 12px);
  width:30px;height:var(--tail-hero);background:var(--tomato);
  clip-path:polygon(0 0,100% 0,18% 100%);border-radius:var(--radius-tail)}}
h1{{margin:0;font-family:var(--font-rounded);font-weight:900;
  font-size:clamp(34px,9vw,var(--fs-quote-hero));line-height:var(--lh-quote);
  color:var(--on-tomato);letter-spacing:0}}
.meta{{margin:2px 0 0 6px;font-size:var(--fs-attribution);color:var(--secondary)}}

/* ---- 搜索 + 筛选：玻璃胶囊，选中只加粗不变色 ---- */
.controls{{position:sticky;top:0;z-index:9;padding:14px 0 12px;
  background:linear-gradient(var(--canvas) 78%,transparent)}}
.search{{display:block;width:100%;appearance:none;border:0;outline:0;
  background:var(--glass-strong);backdrop-filter:blur(14px) saturate(1.4);
  -webkit-backdrop-filter:blur(14px) saturate(1.4);
  border-radius:var(--radius-pill);box-shadow:var(--shadow-strip);
  padding:13px 20px;font:400 var(--fs-body)/1.2 var(--font-ui);color:var(--ink)}}
.search::placeholder{{color:var(--secondary)}}
.search:focus-visible{{box-shadow:0 0 0 2px var(--ink)}}
.chips{{display:flex;gap:2px;overflow-x:auto;scrollbar-width:none;
  margin-top:10px;padding:6px;border-radius:var(--radius-pill);
  background:var(--glass);backdrop-filter:blur(14px) saturate(1.4);
  -webkit-backdrop-filter:blur(14px) saturate(1.4);box-shadow:var(--shadow-strip)}}
.chips::-webkit-scrollbar{{display:none}}
.chip{{flex:0 0 auto;border:0;background:transparent;cursor:pointer;
  border-radius:var(--radius-pill);padding:7px 13px;
  font:400 var(--fs-attribution)/1.2 var(--font-ui);color:var(--ink)}}
.chip.on{{font-weight:700}}
.chip:focus-visible{{outline:2px solid var(--ink);outline-offset:-2px}}

/* ---- 气泡卡片：手切彩纸，边角微歪（不对称圆角），不旋转整卡 ---- */
main{{padding:10px 0 8px}}
.grid{{display:grid;grid-template-columns:1fr;gap:26px var(--bubble-gap)}}
.item{{min-width:0}}
.card{{position:relative;height:100%;
  padding:var(--bubble-padding-v) var(--bubble-padding) 16px;
  box-shadow:var(--shadow-bubble)}}
.card::after{{content:"";position:absolute;bottom:calc(-1 * var(--tail) + 8px);
  width:30px;height:var(--tail);clip-path:polygon(0 0,100% 0,22% 100%)}}
/* 颜色轮换 butter / sky / pink，左上 sheen 用 lit 变体 */
.item:nth-child(3n+1) .card{{background:linear-gradient(135deg,var(--butter-lit),var(--butter) 55%)}}
.item:nth-child(3n+2) .card{{background:linear-gradient(135deg,var(--sky-lit),var(--sky) 55%)}}
.item:nth-child(3n)   .card{{background:linear-gradient(135deg,var(--pink-lit),var(--pink) 55%)}}
.item:nth-child(3n+1) .card::after{{background:var(--butter)}}
.item:nth-child(3n+2) .card::after{{background:var(--sky)}}
.item:nth-child(3n)   .card::after{{background:var(--pink)}}
/* 三种边角漂移变体轮换，邻居不同 */
.item:nth-child(3n+1) .card{{border-radius:14px 16px 18px 14px/19px 14px 15px 16px}}
.item:nth-child(3n+2) .card{{border-radius:18px 14px 14px 17px/14px 17px 19px 14px}}
.item:nth-child(3n)   .card{{border-radius:16px 18px 15px 14px/17px 14px 14px 18px}}
/* 对话式左右交错：尾巴方向与留白镜像 */
.item:nth-child(odd) .card{{margin-right:26px}}
.item:nth-child(odd) .card::after{{left:34px}}
.item:nth-child(even) .card{{margin-left:26px}}
.item:nth-child(even) .card::after{{right:34px;clip-path:polygon(0 0,100% 0,78% 100%)}}
.tag{{display:block;font-family:var(--font-rounded);font-weight:900;
  font-size:var(--fs-attribution);line-height:1;color:var(--ink);margin-bottom:8px}}
.card a{{display:block;color:var(--ink);text-decoration:none;
  font-family:var(--font-rounded);font-weight:700;
  font-size:21px;line-height:1.28;overflow-wrap:anywhere}}
.card a:hover{{text-decoration:underline;text-underline-offset:3px}}
.card a:focus-visible{{outline:2px solid var(--ink);outline-offset:3px;border-radius:4px}}
.sum{{margin-top:8px;font-size:var(--fs-attribution);line-height:1.45;
  color:rgba(22,35,74,.82);overflow-wrap:anywhere}}
.attribution{{margin:calc(var(--tail) - 4px) 6px 0;font-size:var(--fs-attribution);
  line-height:1.2;color:var(--secondary);overflow-wrap:anywhere}}
.item:nth-child(even) .attribution{{text-align:right}}
.empty{{grid-column:1/-1;text-align:center;color:var(--secondary);
  font-size:var(--fs-subtitle);padding:48px 0}}
footer{{text-align:center;font-size:var(--fs-annotation);color:var(--secondary);
  padding:26px var(--margin) 40px;line-height:1.7}}

/* ---- 桌面：多列网格，页眉与控件适配宽屏 ---- */
@media (min-width:700px){{
  header{{padding-top:40px}}
  .controls{{display:grid;grid-template-columns:minmax(260px,420px) 1fr;
    gap:12px;align-items:center}}
  .chips{{margin-top:0}}
  .grid{{grid-template-columns:repeat(2,1fr);gap:30px 18px}}
  .item:nth-child(odd) .card{{margin-right:18px}}
  .item:nth-child(even) .card{{margin-left:18px}}
  .card a{{font-size:var(--fs-section)}}
}}
@media (min-width:1080px){{
  .grid{{grid-template-columns:repeat(3,1fr)}}
}}
@media (prefers-reduced-motion:reduce){{*{{transition:none!important}}}}
</style></head><body>
<div class="wrap">
<header>
  <div class="hero"><h1>羊毛情报局</h1></div>
  <p class="meta" id="meta"></p>
</header>
<div class="controls">
  <input class="search" id="q" type="search" placeholder="搜索：立减金 / Token / 会员 / 游戏…" aria-label="搜索羊毛">
  <nav class="chips" aria-label="分类筛选"><button class="chip on" data-cat="">全部</button>{buttons}</nav>
</div>
<main><div class="grid" id="list"></div></main>
</div>
<footer>自动聚合公开 RSS，未经人工核实，领取条件以官方页面为准。<br>绑卡、实名、自动续费等请自行判断，本站不代领、不收集个人信息。</footer>
<script>
const DATA = {payload};
let cat = "", q = "";
const esc = s => String(s ?? "").replace(/[&<>"']/g, c =>
  ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}}[c]));
const fmt = s => s ? new Date(s).toLocaleString("zh-CN", {{month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit"}}) : "";
document.getElementById("meta").textContent =
  `共 ${{DATA.total}} 条 · 更新于 ${{new Date(DATA.generated_at).toLocaleString("zh-CN")}}（每15分钟自动更新）`;
function render() {{
  const items = DATA.items.filter(i =>
    (!cat || i.category === cat) &&
    (!q || (i.title + i.summary + i.source).toLowerCase().includes(q)));
  document.getElementById("list").innerHTML = items.length ? items.map(i => `
    <article class="item"><div class="card">
      <span class="tag">${{esc(i.category)}}</span>
      <a href="${{esc(i.link)}}" target="_blank" rel="noopener noreferrer">${{esc(i.title)}}</a>
      ${{i.summary ? `<div class="sum">${{esc(i.summary)}}</div>` : ""}}
    </div><p class="attribution">${{esc(i.source)}}${{i.date ? " · " + fmt(i.date) : ""}}</p></article>`).join("")
    : '<p class="empty">没有匹配的羊毛，换个关键词试试</p>';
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
