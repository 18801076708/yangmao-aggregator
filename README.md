# 咩咩小报 · 零 Token 自动聚合站

每 15 分钟定时抓公开 RSS 羊毛源，分类、去重，生成一个卡片式网页。
**全程免费、不耗 Muse token**：抓取跑在 GitHub Actions 免费定时任务上，
网页托管在 GitHub Pages 上，你每天打开固定链接看就行。

## 我的收藏

点卡片上的「收藏」，再打开「我的收藏」按收藏时间从新到旧回查。支持按标题、摘要、来源搜索和分类筛选。保存的是当时的标题、摘要、译文、来源、日期和链接。情报从信息流移除后，仍能查看这些内容。外部活动页可能失效。

未登录、邮箱未验证或直接打开离线文件时，收藏保存在当前浏览器。换设备、换网址或清除浏览器数据前，可导出 JSON 文件备份。导入会保留已有记录。

在线版支持自愿登录。打开「我的收藏」→「登录同步收藏」→「首次使用？注册账号」，为小报单独设置密码，点击验证邮件中的链接，再回到小报点「我已验证」。其他设备用同一邮箱和小报密码登录。验证成功后，新增和取消收藏会同步到云端。退出后只显示本机记录。

首次登录**不会自动上传旧收藏**。点「合并本机收藏」并确认后，会上传本机独有的记录，保留本机原件。同一设备上，退出账号后仍可看到原先的本机收藏。同步中请等待完成后再关闭页面。

### 收藏数据和权限

- 线上使用 Firebase Spark 免费方案，邮箱登录由 Firebase Authentication 处理。Cloud Firestore 的默认数据库位于香港。项目未启用付费备份，网页不加载 Analytics。
- 每位用户的记录位于 `users/{uid}/bookmarks/{id}`。网页客户端只能读写当前已验证账号的记录。项目管理员可通过控制台管理数据。收藏内容不会写入 Git 仓库或静态页面。
- [数据库访问规则](V1.0-收藏访问规则-2026-12-25.rules)是线上规则的副本。Pages 更新只发布网页。自行部署请使用自己的 Firebase 项目，启用邮箱密码登录，先发布访问规则，再替换 `render_html()` 中的网页应用配置。仅保留本地功能时，可将 `cloudEnabled` 设为 `false`。不要把服务账号密钥放入网页。
- 登录或恢复登录时才加载 Firebase SDK。云端不可用时可退出登录使用本机收藏，重新连接后手动合并。

## 中英文阅读

页面默认显示中文，搜索框旁可切换 English。标题和摘要支持查看原文，搜索同时覆盖原文、译文和来源。阅读语言保存在当前浏览器里。译文可能有误，金额、时间和领取条件请核实原文和官方活动页。

运行 `python3 fetch.py` 时，`reading.py` 复用上次页面中的译文，原站的公开 Actions 构建也会读取上一次发布的页面。新增文本在构建机器上使用 [M2M100](https://huggingface.co/facebook/m2m100_418M) 的 [CPU 量化版](https://huggingface.co/jncraton/m2m100_418M-ct2-int8) 翻译，无需 API 密钥。模型支持范围外的语言、无法识别的文本或翻译失败时保留原文。

干净环境有新内容要翻译时，需从 Hugging Face 下载约 496 MB 的模型文件，并通过 pip 安装固定版本的依赖。模型按 SHA-256 校验，保存在项目的 `.reading` 目录，可用 `YANGMAO_CACHE` 改位置。GitHub 的新运行器没有本地缓存时会重新下载。发布目录只有静态文件，读者不会下载模型。网站未配置付费翻译接口、付费运行器或远程模型推理服务。

## 为什么免费（以及一个重要前提）

| 环节 | 用什么 | 费用 |
|---|---|---|
| 定时抓取 | GitHub Actions（公开仓库） | 免费 |
| 网页托管 | GitHub Pages（公开仓库） | 免费 |
| 数据源 | 各站公开 RSS | 免费 |
| 域名 | GitHub 送的 `*.github.io` 子域名 | 免费 |

⚠️ **仓库必须是 Public（公开）的才全免费。** 私有仓库的 Pages 在免费账号下
可能不可用或收费，所以建仓库时一定要选 **Public**。仓库里只有抓取脚本和
公开聚合数据，没有任何个人信息，公开没问题。

## 零基础部署（约 5 分钟，只做一次）

1. 注册 GitHub 免费账号：<https://github.com/signup>（已有账号跳过，不要选付费套餐）
2. 新建仓库：右上角 `+` → **New repository**，名字随便起（如 `yangmao`），
   **Visibility 选 Public**，其他默认，点 **Create repository**
3. 上传文件：在仓库页点 **uploading an existing file**（或 Add file → Upload files），
   把本文件夹里的 `fetch.py`、`reading.py`、`design-tokens.css`、`site` 和 `.github` 文件夹拖进去，点 **Commit changes**
   - 注意：`.github/workflows/update.yml` 必须保持这个路径，拖整个文件夹最稳妥；
     如果网页上传丢了隐藏文件夹，就在仓库里手动建文件
     `.github/workflows/update.yml`，把内容粘进去
4. 触发第一次运行：仓库 **Actions** 页 → 左边选「每15分钟更新羊毛站」→
   **Run workflow**。等运行成功（workflow 里带了自动开启 Pages，
   不用再去 Settings 手动操作）
5. 拿到链接：Settings → Pages 里会显示网址，形如
   `https://你的用户名.github.io/yangmao/`。收藏它，每天打开看。
   之后每 15 分钟定时更新，不用再管。

## 数据源（2026-12-24 实测）

| 名称 | RSS 地址 | 验证结果 |
|---|---|---|
| 省省吧·全部优惠 | https://sheng.playai.ren/feed.xml | HTTP 200，966 条，含大量立减金/红包 |
| 省省吧·AI大模型 | https://sheng.playai.ren/feed/category/ai.xml | HTTP 200，16 条 |
| 云天明出海 | https://ytm.app/feed/ | HTTP 200，20 条，按关键词过滤收录 |
| WorthIt 出海羊毛周刊 | https://worthit.cv/feed.xml | HTTP 200，537 条，只收 /weekly/item/ 条目并限 80 条 |
| GamerPower | https://www.gamerpower.com/rss/giveaways | HTTP 200，14 条免费游戏 |
| LootScraper | https://feed.eikowagenknecht.com/lootscraper.xml | HTTP 200，30 条免费游戏/资产 |

| Techno360 | https://techno360.in/feed/ | HTTP 200，10 条，关键词过滤收 8 条 |
| もくもくもこブログ | https://mokumokumoko.com/feed/ | HTTP 200，10 条，关键词过滤收 2 条 |
| Darrel Wilson | https://darrelwilson.com/feed/ | HTTP 200，10 条，关键词过滤收 5 条 |
| V2EX | https://www.v2ex.com/feed/tab/all.xml | HTTP 200，60 条，只收羊毛/免费相关 6 条 |
| GitHub 搜索 | api.github.com/search/repositories（免登录） | HTTP 200，每次构建发 1 个请求，收 20 条 |

本地运行结果（2026-12-24 更新后）：共收录 398 条（立减金/红包 146、优惠/兑换码 136、
API/Token 49、免费游戏 27、域名/托管 16、AI会员 10、平台会员 10、服务器/云电脑 3、正版软件 1）。

### 用户指定帖子里提到的网站，逐个处理结果

| 网站 | 结果 |
|---|---|
| worthit.cv | ✅ 已加（WorthIt 出海羊毛周刊） |
| github.com | ✅ 已加（免登录搜索 API 搜 free credits 等，每次构建 1 个请求） |
| techno360.in | ✅ 已加 RSS |
| mokumokumoko.com | ✅ 已加 RSS（日文学生优惠博客，关键词过滤） |
| darrelwilson.com | ✅ 已加 RSS（关键词过滤） |
| easyhosting.app | ❌ 无 RSS/Atom（常见 feed 路径全 404，首页无 feed 声明），抓不了 |
| ping4u.cc | ❌ 无 RSS/Atom（同上），抓不了 |
| V2EX | ✅ 已加官方 feed，关键词过滤防灌水 |
| LINUX DO | ❌ Discourse .rss 返回 403（反爬），不绕，抓不了 |
| Reddit | ❌ subreddit .rss 返回 404，抓不了 |
| X | ❌ 无免费公开 RSS，需付费 API，不用第三方付费桥 |
| Steam / Epic | ✅ 已由 GamerPower + LootScraper 覆盖 |
| 各大科技论坛 / 产品官方网站 | 靠上面各源 + 关键词分类覆盖；配图产品（七牛云 Conatus、阿里魔搭、Oracle Cloud、Azure、WinXDVD、Google AI Plus、腾讯云 TokenHub、Spotify Premium、Claude Duet）已加进分类关键词，相关条目出现即自动归类 |

## 怎么改

- **增删数据源**：编辑 `fetch.py` 顶部的 `SOURCES`，照格式加一行
  `{"name": "名字", "url": "RSS地址"}`；`filter` 是只收命中关键词的条目，
  `limit` 是该源最多收多少条
- **改分类关键词**：编辑 `fetch.py` 里的 `CATEGORIES`，顺序即优先级
- **改更新频率**：编辑 `.github/workflows/update.yml` 里的 cron，
  如 `17 */3 * * *` 是每 3 小时一次（时间是 UTC）
- 改完提交到仓库，下一次定时运行自动生效；想立刻生效就在 Actions 页手动 Run

## 失效了怎么办

- 某个源抓不到：脚本会自动跳过它，网站照常更新，页面数据 `data.json`
  里 `sources` 字段会记录哪个源失败、什么错误
- 全部源都失败：网站保留上一次成功的内容（Actions 部署的是本次生成结果，
  若条数为 0 先检查 Actions 日志）
- 定时任务停了：GitHub 对长期无活动的仓库可能暂停定时任务，
  去 Actions 页手动 Run 一次即可恢复
- 想停用：仓库 Settings 里删掉仓库，或 Actions 页禁用该 workflow

## 免责声明

本站是自动聚合搬运公开 RSS，**未经人工核实**，可能有过期、失效或条件变更的活动。
领取条件、截止时间、是否绑卡/实名/自动续费，一律以官方页面为准。
本站不代领、不绑卡、不实名、不收集个人信息；看到要求先付费/转账才能领的，
直接关掉，那是骗局。
