# BossZhipin Reverse：Boss 直聘反调试绕过与浏览器 RPC

> 这个项目首先解决的不是“怎样调用 Boss 接口”，而是 **怎样让 Boss 页面在打开 DevTools、注入调试代码和接受远程 RPC 时继续稳定运行**。
>
> 核心能力是：mitmproxy 在 HTTPS 响应阶段中和 Boss 的多层反调试与惩罚链，再把已登录的真实 Chrome 变成 Python 可调用的 RPC 执行端。

仓库当前只支持 **Boss 直聘**。`SitePlugin` 只是内部代码边界，不代表其他站点已适配或实测。

```text
Boss SEO / SPA JavaScript
          |
          v
mitmproxy 解密 HTTPS 响应
          |
          +--> 13 类规则中和 Bm / Rm / XCID / XCIT / 清屏 / 内存炸弹
          |         |
          |         v
          |    core/patching.py 实际改写，flow.response.set_text() 返回浏览器
          |
          +--> HTML 注入运行时兜底 + RPC poller + Boss ABC 桥
                    |
                    v
             已登录的真实 Chrome
                    |
                    v
         Python / FastAPI 发 RPC，让浏览器带真实登录态执行 fetch
```

## 反调试绕过是项目主线

Boss 的反调试逻辑并不只存在于一个 `main.js`。同一套危险逻辑会复制到 SEO `main.js` 和 SPA `vendor-*` / `app~*` bundle 中；短变量名会随构建变化，但部分方法名和副作用结构相对稳定。

项目当前处理的检测与惩罚如下：

| 检测/惩罚层 | Boss 行为 | 当前中和方式 |
|---|---|---|
| `Bm()` 主链 | 检测 DevTools 或原生对象被修改后退站、关闭/回退、页面 blur、上报 `method_modify` 并触发内存惩罚 | 定位完整函数，按大括号配对把函数体替换为 `{}` |
| `function t()` + `Sign.encryptPwd()` | 二级完整性比较，异常时进入惩罚逻辑 | 清空完整函数体 |
| `Rm()` | 检查 `[native code]`、原生方法和对象类型是否被 hook | 在函数入口插入 `return` |
| `XCID()` / `XCIT()` | Getter + `console.log` DevTools 探针，约 500 ms 周期执行并伴随刷屏 | 同时覆盖 Babel 转译写法和 ES6 类方法写法，入口直接 `return` |
| console flood / clear | 多种包装器反复 `console.clear()`、`table()`、刷日志 | 只替换包装器定义，不碰正常业务的 `.clear()` 调用 |
| 内存炸弹 | `new Array(1eN).fill(...)`、`.repeat(1eN)` 配合循环/递归快速 OOM | 把分配或重复量降为 `1` |
| reload loop | 检测后重复刷新，阻断分析 | HTML 注入脚本对连续 reload 做节流阻断 |
| 窗口尺寸探针 | 通过 `outerWidth/outerHeight` 差值推断 DevTools | 运行时 getter 返回稳定尺寸 |

仍需明确区分的边界：

- `Ef` 快捷键检测和 setter/时序探针已经定位，但当前没有独立 patch 规则。
- 当前实现是 **mitm 响应改写**，不是 URL 到本地文件的替换系统。
- 仓库没有自动替换轮换 `security-js`、本地 bundle 版本管理、hash 校验或一键回滚机制。
- [`docs/BOSS_DEEP_DIVE.md`](docs/BOSS_DEEP_DIVE.md) 中“文件替换 + 外部 Python”是逆向研究路线，不是已经交付的项目功能。

### 为什么不能简单改成 `if(false)`

`Bm` 的门控逻辑中，检查全部通过才是安全分支，`else` 才包含上报和内存炸弹。直接把条件改成 `false` 会强制进入惩罚分支，结果不是绕过，而是主动触发退站、上报和 OOM。

本项目采用的原则是：

> 中和检测器本身，让安全分支和惩罚分支都不执行；不要在没有还原控制流语义前翻转条件。

### 实际改写不是“正则命中就算成功”

反调试改写由 [`core/patching.py`](core/patching.py) 统一执行，mitm 运行时和离线验证器使用同一套代码：

1. 先执行 `mode="sub"` 的表达式替换，处理 `XCID/XCIT`、`Rm`、清屏包装器和内存炸弹。
2. 再收集 `mode="body"` 的完整函数签名。
3. 从文件末尾向前处理，避免前一次替换导致后续 offset 漂移。
4. 用大括号配对找到完整函数体，跳过字符串和块注释。
5. 由 [`core/mitm_addon.py`](core/mitm_addon.py) 调用 `flow.response.set_text()`，把修改后的响应真正交给 Chrome。

规则与职责：

| 文件 | 作用 |
|---|---|
| [`sites/boss/patches.py`](sites/boss/patches.py) | 13 类 Boss 反调试签名与替换策略 |
| [`core/patching.py`](core/patching.py) | 运行时和验证器共用的纯 patch 引擎 |
| [`core/mitm_addon.py`](core/mitm_addon.py) | 拦截 JS 响应、应用 patch、注入运行时兜底与 RPC |
| [`scripts/healthcheck.py`](scripts/healthcheck.py) | 动态发现当前 SEO/SPA bundle，检查签名是否仍存在 |
| [`scripts/validate_boss_patches.py`](scripts/validate_boss_patches.py) | 对当前真实 bundle 执行实际改写，并逐个运行 `node --check` |
| [`tests/test_patching.py`](tests/test_patching.py) | 验证表达式替换、函数体替换和不平衡函数体拒绝逻辑 |

## 当前验证证据

最新一轮线上只读验证：**2026-07-28**。

| 证据层级 | 当前结果 |
|---|---|
| 当前 bundle 发现 | SEO `v5464`，SPA `v6715`，共发现并下载 18 个 JS bundle |
| 签名健康检查 | `Bm`、`function-t-encryptPwd`、`Rm`、两种 `XCID/XCIT`、两种内存炸弹、4 种清屏规则全部命中 |
| 真实改写 | 3 个 bundle 发生修改：SEO `main.js`、SPA `vendor-1`、SPA `app~3` |
| 改写后语法 | 18/18 bundle 通过 Node `--check` |
| 浏览器动态验证 | 之前在真实登录态 Chrome 打开 F12，用户确认页面不退站、不刷屏、不 OOM |
| RPC | 真实浏览器 `eval` / `cookie` / `fetch_url` 闭环通过 |
| Boss 业务 | `search` / `list_cities` / `list_industries` / `list_chats` / `gen_stoken` / 单次 `greet` 跑通 |
| 存储与管道 | JSONL / SQLite / CSV 写读通过，pipeline 去重与过滤生效 |

这些证据不能互相替代：

- 正则命中只能证明“候选结构还存在”。
- Node 语法通过证明“改写后的文件可解析”，不等于浏览器行为已验证。
- 注入标记与 F12 存活才是当前浏览器反调试绕过的动态证据。
- 登录态接口成功才是 RPC 业务闭环证据。

浏览器动态结果会随 Boss 版本、登录态和 Chrome 环境变化；不能只凭历史 F12 结果永久宣称完全可用。

## RPC 是反调试绕过后的执行层

反调试中和成功后，mitm 才能稳定向 Boss HTML 注入 RPC poller。调用链是：

```text
Python / CLI
  -> FastAPI 创建任务和 Future
  -> asyncio.Queue
  -> Boss 页面内的 poller 取任务
  -> Chrome 使用 credentials=include 发真实请求
  -> 浏览器回传响应
  -> Python 解析、持久化并触发 pipeline
```

这种方式不伪造 TLS、UA、`sec-ch-ua`、cookie 漂移或常规 `__zp_stoken__` 行为，而是让已登录 Chrome 原生处理。

**Boss 操作**：`search` / `search_pages` / `greet` / `greet_selected` / `auto_greet` / `list_chats` / `get_history_msg` / `list_cities` / `list_industries` / `get_cookie` / `gen_stoken` / `capture`

`greet` 会真实给招聘者发消息，批量使用前必须确认目标、数量和间隔。

反调试控制流、token、seed 生命周期和 cookie 编码证据详见 [`docs/BOSS_DEEP_DIVE.md`](docs/BOSS_DEEP_DIVE.md)。

---

## ⚡ 5 分钟跑通

```powershell
cd BossZhipin_reverse

# 一次性安装（venv + mitm CA 证书）
.\scripts\setup.ps1

# 启动前先确认当前 Boss bundle 仍可安全改写
.\.venv\Scripts\python scripts\healthcheck.py boss
.\.venv\Scripts\python scripts\validate_boss_patches.py

# 一键启全部 (FastAPI + mitm + Chrome)
.\.venv\Scripts\python cli.py go
```

弹出的 Chrome 会使用独立 profile 并经过本项目 mitm。先完成 Boss 登录，再打开 DevTools 验证页面是否保持稳定；不要把“脚本语法通过”当作 F12 动态绕过已经通过。

另开一个终端，开始用：

```powershell
# 搜职位
python cli.py search "算法工程师"

# 搜 + 过滤 + 自动招呼
python cli.py greet "算法工程师" 5 --min-salary 25 --brand 大厂 -y

# 调用 Boss 业务操作
python cli.py op boss search query=Python city=101020100

# 远程调浏览器
python cli.py rpc eval "Object.keys(window).length"
python cli.py rpc cookie

# 实时看请求流（先 cli.py capture on）
python cli.py capture watch
```

---

## 🎯 CLI 命令全集

```
启动:
  cli.py go                                      一键启 server + mitm + chrome
  cli.py serve                                   只启 FastAPI

业务:
  cli.py sites                                   查看 Boss 插件与操作
  cli.py search <query> [--city N --page-size N]
  cli.py greet <query> [N] [--min-salary K --brand X --exclude kw1 kw2 -i -y]
  cli.py op boss <op> key=val key=val            调 Boss 操作

抓包:
  cli.py capture on / off / status / clear
  cli.py capture list [--limit N --q substring]
  cli.py capture get <idx>                       看完整请求
  cli.py capture watch                           SSE 实时流

远程浏览器:
  cli.py rpc eval "<js>"
  cli.py rpc cookie
  cli.py rpc fetch <url>

存储:
  cli.py storage backends                        看可用后端
  cli.py storage use jsonl                       默认
  cli.py storage use sqlite --path ./data/db.sqlite
  cli.py storage use csv --root ./data/csv
  cli.py storage use mysql --host x --user y --password z --database d
  cli.py storage tables / read <table>

健康:
  cli.py health boss                             反调试签名还匹配当前 JS 吗
  scripts/validate_boss_patches.py               实际改写 + Node 语法验证

管道（数据处理钩子）:
  cli.py pipeline list                           看注册的处理器
  cli.py pipeline reload                         改了 pipelines/*.py 后重载

stats                                            RPC 计数等
```

---

## 🏗️ 架构

```
┌─────────────────────────────────────────────────────┐
│  CLI (cli.py) / 第三方脚本 / curl / Postman          │
└──────────────────┬──────────────────────────────────┘
                   │ HTTP
┌──────────────────▼──────────────────────────────────┐
│  FastAPI (core/server.py, port 9999)                │
│   /api/sites · /api/health · /api/capture           │
│   /api/storage · /api/pipelines                     │
│   /rpc/req · /rpc/poll · /rpc/result                │
│   /docs (auto-generated OpenAPI UI)                 │
└──────────────────┬──────────────────────────────────┘
                   │ asyncio.Queue
┌──────────────────▼──────────────────────────────────┐
│  Browser (Chrome, 独立 user-data-dir)                │
│   - mitm 注入的 RPC poller (poll → exec → return)    │
│   - Boss inject 把 iframe ABC 暴露到顶层              │
│   - 真实 cookie / TLS / UA / sec-ch-ua              │
└──────────────────┬──────────────────────────────────┘
                   │ fetch / xhr
┌──────────────────▼──────────────────────────────────┐
│  mitm (core/mitm_addon.py, port 8888)               │
│   - 识别 Boss SEO / SPA JavaScript                    │
│   - patch Bm/Rm/XCID/XCIT/清屏/内存炸弹               │
│   - 注入 reload/窗口尺寸兜底、RPC poller、ABC 桥       │
│   - 抓包推送给 server (走 pipeline + SSE)             │
└──────────────────┬──────────────────────────────────┘
                   │ TLS
              Boss 直聘服务端
```

详见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

---

## 📁 目录

```
BossZhipin_reverse/
├── cli.py                      ★ 用户主入口
├── core/
│   ├── server.py               FastAPI: RPC + API + Capture
│   ├── mitm_addon.py           mitmproxy addon
│   ├── patching.py              运行时/验证器共用的 JS patch 引擎
│   ├── rpc.py                  浏览器 ↔ python 协议
│   └── browser.py              Chrome 启动器
├── sites/
│   ├── _base.py                SitePlugin ABC
│   └── boss/
│       ├── __init__.py         BossPlugin
│       ├── patches.py          反调试函数签名
│       ├── operations.py       业务操作
│       └── injection.js        注入到 Boss 页面
├── storage/                    存储后端
│   ├── jsonl_storage.py / sqlite / csv / excel / mysql
├── pipelines/                  ★ 数据处理钩子
│   ├── example_filter.py       (示例: 删低薪)
│   ├── example_dedup.py        (示例: 去重)
│   └── example_webhook.py      (示例: 发外部)
├── scripts/
│   ├── setup.ps1               一次性安装
│   ├── doctor.ps1              环境体检
│   ├── healthcheck.py          当前 bundle 签名健康检查
│   └── validate_boss_patches.py 实际改写 + Node 语法验证
├── docs/
│   ├── ARCHITECTURE.md
│   ├── BOSS_DEEP_DIVE.md
│   ├── PLUGIN_GUIDE.md
│   └── REVERSE_ENGINEERING.md
├── tests/
│   ├── gen_external_request.py 外部 requests + gen_stoken 示例
│   ├── greet_from_csv.py       从 CSV 批量打招呼示例
│   └── test_*.py               patch/抓包开关/业务语义回归
├── SKILL.md                    AI Agent 用文档
└── data/                       运行时（gitignored）
```

---

## 🧩 为什么仍保留 SitePlugin

`sites/_base.py` 与 `sites/boss/` 的边界用于隔离 Boss 特定的 patch、注入和业务接口，方便独立健康检查与回归。
它是内部代码组织方式，而不是对外承诺的多站点框架。[docs/PLUGIN_GUIDE.md](docs/PLUGIN_GUIDE.md) 仅作为边界设计参考保留。

---

## 🔌 数据钩子（pipelines）

爬到的数据可以走多层处理，用户随便写 .py 文件：

```python
# pipelines/my_filter.py
from pipelines import on

@on("record", table="boss_jobs")
def drop_low_salary(record):
    if salary_k(record["salaryDesc"]) < 20:
        return None  # 丢弃
    return record

@on("greet:after")
def notify_slack(result):
    requests.post("https://hooks.slack.com/...", json=result)
    return result
```

当前实际触发的事件: `record`（可用 `table=...` 过滤）/ `capture` / `<operation>:after`

---

## ⚠️ 在浏览器之外用 `__zp_stoken__`？先看编码

走本项目主路径（`fetch_url`，**浏览器自己发请求**）时，token 的生成、cookie 编码、TLS 全由浏览器原生处理，
**你什么都不用管**。

但如果你想**自己生成 token 拿到浏览器外面用**（`gen_stoken` + 自己 `requests` 发）：token 里含 `+` 和 `/`，
**入 cookie 前必须 URL 编码**（`encodeURIComponent` / `quote(token, safe='')`），否则服务端把 `+` 解成空格 →
token 损坏 → `code:37`。`gen_stoken` 已直接返回 `token_encoded` 供外部使用。

- seed 来源、缓存、复用次数、编码隔离实验 → [`docs/REVERSE_ENGINEERING.md`](docs/REVERSE_ENGINEERING.md)
- 可跑通的外部请求例子 → [`tests/gen_external_request.py`](tests/gen_external_request.py)

> 调试铁律：“浏览器能成、自己 replay 不成”时，**先 byte-diff 两边真实 cookie/请求**，别先猜算法。

---

## 🩺 反调试升级了？

`cli.py health boss` 报 patch 失配时：

1. `cli.py health boss` 会先拉当前入口页，自动发现最新 SEO / SPA JS bundle，再逐个检查 patch 签名
2. 把失配的 bundle 下载到本项目 `tmp/boss-analysis/`，连同 [`SKILL.md`](SKILL.md) 交给 AI 定位
3. AI 确认安全/惩罚分支后更新 `sites/boss/patches.py`
4. 运行 `python scripts/validate_boss_patches.py`，验证真实改写和全部 JS 语法
5. 登录后再做注入标记、F12 和只读 Boss 接口回归

`SKILL.md` 是为 AI Agent 写的项目说明书 —— 任何 AI 拿到都能上手。

---

## 📜 法律 / 安全

- 仅供学习反爬和**个人合理使用**
- 不要用于大规模采集 / 攻击 / 商业爬虫
- Boss 源代码（main.js 等）只能临时放在本项目 `tmp/`，不进入 Git
- 使用时应遵守 Boss 直聘用户协议与适用法律

## License

MIT
