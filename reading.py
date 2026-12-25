"""为静态页生成双语文本。仅在本机或公开仓库的标准构建中运行，不调用翻译服务。"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parent
CACHE = Path(os.environ.get("YANGMAO_CACHE", ROOT / ".reading"))
MODEL = CACHE / "m2m"
# facebook/m2m100_418M (MIT)，CTranslate2 的 CPU 量化权重，不加载仓库中的代码。
BASE = ("https://huggingface.co/jncraton/m2m100_418M-ct2-int8/resolve/"
        "7c1b2620a4e58dacecbd8bf89cfd6da7eb9eb7b0/")
FILES = {
    "config.json": "4244772990e30069563e3ddfb4ad6dc95bdfd2ac3de667ea8858c9b0a8433fa8",
    "shared_vocabulary.json": "7eb5d0ff184c6095c7c10f9911c0aea492250abd12854f9c3d787c64b1c6397e",
    "sentencepiece.bpe.model": "d8f7c76ed2a5e0822be39f0a4f95a55eb19c78f4593ce609e2edbc2aea4d380a",
    "model.bin": "d6703dd9f920ff896e45c3d97b490761bed5944937b90bbe6a7245f5652542d4",
}
PACKAGES = ("ctranslate2==4.6.0", "sentencepiece==0.2.1", "numpy==2.0.2",
            "py3langid==0.3.0", "pyyaml==6.0.3", "setuptools==78.1.1")
MARKER = '<script type="application/json" id="reading-v1">'
PUBLISHED = "https://18801076708.github.io/yangmao-aggregator/"
HAN = re.compile(r"[\u3400-\u9fff]")
KANA = re.compile(r"[ぁ-ヿ]")
HANGUL = re.compile(r"[가-힣]")


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def prepare():
    # 依赖与权重限于构建目录，不会打入 Pages 产物或修改系统 Python。
    MODEL.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        path = MODEL / name
        if path.exists() and digest(path) == expected:
            continue
        with tempfile.NamedTemporaryFile(dir=MODEL, delete=False) as out:
            tmp = Path(out.name)
            try:
                with urllib.request.urlopen(BASE + name, timeout=45) as response:
                    shutil.copyfileobj(response, out)
                out.close()
                if digest(tmp) != expected:
                    raise ValueError(f"翻译模型校验失败 {name}")
                tmp.replace(path)
            finally:
                tmp.unlink(missing_ok=True)
    lib = CACHE / ("packages-" + sys.implementation.cache_tag)
    if not (lib / "ctranslate2").is_dir():
        subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
                        "--only-binary=:all:", "--no-deps", "--target", str(lib),
                        "--index-url", "https://pypi.org/simple", *PACKAGES],
                       check=True, timeout=120, stdout=sys.stderr)
    sys.path.insert(0, str(lib))


def language(text):
    import py3langid
    if KANA.search(text):
        return "ja"
    if HANGUL.search(text):
        return "ko"
    han = len(HAN.findall(text))
    if han and len(re.findall("[a-zA-Z]", text)) <= 10 * han:
        return "zh"
    if re.search("[a-zA-Z]", text) and han:
        return "en"
    return py3langid.classify(text)[0]


# 高频机构名和活动术语用对照表，避免将专名误译成普通词。
NAMES = {
    "工商银行": "ICBC", "工行": "ICBC", "工银": "ICBC", "农业银行": "Agricultural Bank of China",
    "农行": "ABC", "邮储银行": "PSBC", "邮储": "PSBC", "中国银行": "Bank of China",
    "建设银行": "China Construction Bank", "建行": "CCB", "交通银行": "Bank of Communications",
    "华夏银行": "Hua Xia Bank", "华夏": "Hua Xia", "民生银行": "China Minsheng Bank",
    "民生": "Minsheng", "平安银行": "Ping An Bank", "平安": "Ping An", "招商银行": "China Merchants Bank",
    "浦发银行": "SPD Bank", "浦发": "SPD Bank", "广发银行": "China Guangfa Bank", "广发": "CGB",
    "兴业银行": "Industrial Bank", "兴业": "Industrial Bank", "中信银行": "CITIC Bank",
    "中国银联": "China UnionPay", "银联": "UnionPay", "支付宝": "Alipay", "微信": "WeChat",
    "云闪付": "UnionPay App", "京东": "JD.com", "美团": "Meituan", "携程": "Trip.com",
    "华住会": "H Rewards", "锦江荟": "Jin Jiang Rewards", "万事达": "Mastercard",
    "汇丰香港": "HSBC Hong Kong", "腾讯视频": "Tencent Video", "淘宝": "Taobao",
}
TERMS = {
    "微信立减金": "WeChat Pay voucher", "微信支付": "WeChat Pay", "立减金": "payment voucher",
    "信用卡": "credit card", "借记卡": "debit card", "支付券": "payment coupon",
    "限时免费": "free for a limited time", "免费额度": "free quota", "年终狂欢": "year-end promotion",
    "话费": "mobile credit", "红包": "cash reward", "返现": "cashback", "i豆": "iBeans",
    "领券": "get coupons", "抽奖": "prize draw", "积分": "reward points",
    "领取": "claim", "出海羊毛周刊": "WorthIt Weekly",
}
GLOSSARY = {**NAMES, **TERMS}
TERMS_RX = re.compile("|".join(map(re.escape, sorted(GLOSSARY, key=len, reverse=True))))


def normalize(text, src):
    if src == 'zh':
        text = re.sub(r'([0-9][0-9.,]*)\s*元', r'\1 人民币', text)
        text = re.sub(r"(?<![0-9.])([1-9](?:\.[0-9])?)折",
                      lambda m: f" {100 - round(float(m[1]) * 10)}% off ", text)
        text = TERMS_RX.sub(lambda m: " " + GLOSSARY[m[0]] + " ", text).strip()
    return text


def translate(texts):
    prepare()
    import ctranslate2
    import sentencepiece
    sp = sentencepiece.SentencePieceProcessor(model_file=str(MODEL / "sentencepiece.bpe.model"))
    engine = ctranslate2.Translator(str(MODEL), device="cpu", compute_type="int8",
                                   intra_threads=min(os.cpu_count() or 2, 4))
    langs = {t[2:-2] for t in json.loads((MODEL / "shared_vocabulary.json").read_text())
             if t.startswith("__") and t.endswith("__")}
    pairs = {text: [None, None] for text in texts}
    jobs = []
    for text in texts:
        src = language(text)
        if src not in langs:
            continue
        body = text
        prefix = ""
        if src == "zh":
            brand, sep, rest = text.partition("；")
            if sep and brand in NAMES and rest:
                prefix, body = NAMES[brand] + " · ", rest
        normalized = normalize(body, src)
        if src == "zh" and not HAN.search(normalized):
            pairs[text] = [text, prefix + re.sub(r" +", " ", normalized)]
            continue
        tokens = [f"__{src}__", *sp.encode(normalized, out_type=str), "</s>"]
        for index, target in enumerate(("zh", "en")):
            if src == target:
                pairs[text][index] = text
            else:
                jobs.append((tokens, f"__{target}__", text, index, prefix))
    jobs.sort(key=lambda row: len(row[0]))
    for start in range(0, len(jobs), 32):
        batch = jobs[start:start + 32]
        results = engine.translate_batch(
            [row[0] for row in batch], target_prefix=[[row[1]] for row in batch],
            beam_size=2, max_decoding_length=min(320, len(batch[-1][0]) * 3 + 16),
            no_repeat_ngram_size=5)
        for (_, _, text, index, prefix), result in zip(batch, results):
            value = sp.decode(result.hypotheses[0][1:]).strip()
            if index == 0 and re.search(r"\bcredits\b", text, re.I) and not re.search(r"credit card|loan", text, re.I):
                value = value.replace("贷款", "额度").replace("信用卡", "额度").replace("信贷", "额度")
            if value and (index or HAN.search(value)):
                if index and "元" in text and "美元" not in text and "$" not in text:
                    value = re.sub(r"\$([0-9])", r"CNY \1", value)
                pairs[text][index] = prefix + value
    return pairs


def fixed_title(item):
    """保留原始项目名、游戏名、平台名和版本标识。"""
    title = item["title"]
    if item["source"] == "GitHub 搜索" and "/" in title:
        summary = item.get("summary") or ""
        # 仓库标识不能按字面翻译。用简介里的用途提示，保留可核对的名称。
        topics = (
            ("status page|uptime", "网站状态监测"),
            ("image gallery|photo album", "在线相册"),
            ("free[- ]tier.*limit|free[- ]tier.*catalog", "免费额度查询"),
            ("dashboard|benchmark", "数据看板"),
            ("newsletter|news feed", "资讯简报"),
            ("voice assistant", "语音助手"),
            ("chatbot|chat bot", "聊天机器人"),
            ("agent", "智能体工具"),
            ("language model|\\bllm\\b", "大模型工具"),
        )
        topic = next((name for rule, name in topics if re.search(rule, summary, re.I)), "GitHub 项目")
        return [topic + " · " + title.split("/", 1)[1], title]
    game = re.fullmatch(r"(.+?) \((Game|Loot|Asset), (.+?)\) - (.+)", title)
    if game:
        store, kind, device, name = game.groups()
        offer = {"Game": "游戏限免", "Loot": "游戏礼包", "Asset": "免费素材"}[kind]
        return [f"{store} {offer}《{name}》（{device}）", title]
    game = re.fullmatch(r"(.+) \((.+?)\) (Key |DLC )?Giveaway", title)
    if game:
        name, platform, kind = game.groups()
        offer = {"Key ": "激活码", "DLC ": "扩展包"}.get(kind, "")
        return [f"{platform} 免费领取《{name}》{offer}", title]


def cached(page, wanted):
    """旧页只作文本缓存，绝不执行。按原文匹配，变更后重新翻译。"""
    if MARKER not in page:
        return {}
    data = json.loads(page.split(MARKER, 1)[1].split("</script>", 1)[0])
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if k in wanted and isinstance(v, list)
            and len(v) == 2 and all(isinstance(t, str) and 0 < len(t) <= 1200 for t in v)}


def readings(items):
    texts = {i[k] for i in items for k in ("title", "summary") if i.get(k)}
    pairs = {}
    try:
        pairs.update(cached((ROOT / "site/index.html").read_text(encoding="utf-8"), texts))
    except (OSError, ValueError):
        pass
    for text in texts:
        # 纯链接、兑换码或编码串不作为自然语言发送给模型。
        if re.fullmatch(r"https?://\S+|[A-Za-z0-9_+-]+:[A-Za-z0-9+/=]+\(base64\)|[A-Z0-9_-]{5,}", text):
            pairs[text] = [text, text]
    for item in items:
        fixed = fixed_title(item)
        if fixed:
            pairs.setdefault(item["title"], fixed)
    if os.getenv("GITHUB_ACTIONS") == "true":
        # 私有仓库不增加翻译计算；只对原公开站点读取上次发布的译文。
        try:
            repo = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())["repository"]
            if repo["private"] is not False:
                return pairs
        except (OSError, ValueError, KeyError, TypeError):
            return pairs
        if repo.get("full_name") == "18801076708/yangmao-aggregator" and texts - pairs.keys():
            try:
                with urllib.request.urlopen(PUBLISHED, timeout=8) as response:
                    previous = response.read(4000000).decode("utf-8")
                pairs.update(cached(previous, texts - pairs.keys()))
            except (OSError, ValueError):
                pass
    missing = sorted(texts - pairs.keys())
    if missing:
        try:
            # 独立进程限制生成时间。下载或翻译失败时，继续发布可阅读的原文。
            run = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve())],
                                 input=json.dumps(missing), text=True, capture_output=True,
                                 timeout=540, env={**os.environ, "OPENBLAS_NUM_THREADS": "1"})
            if run.returncode:
                raise RuntimeError(run.stderr[-400:])
            pairs.update(json.loads(run.stdout))
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            print(f"[翻译] 未完成的部分保留原文：{exc}", file=sys.stderr)
    print(f"[翻译] {len(texts)} 段文本，新增 {len(missing)}，"
          f"中英双语就绪 {sum(all(v) for v in pairs.values())}")
    return pairs


if __name__ == "__main__":
    print(json.dumps(translate(json.load(sys.stdin))))
