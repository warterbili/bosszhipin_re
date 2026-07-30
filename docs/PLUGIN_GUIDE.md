# Boss 能力边界维护指南

## 定位

本项目只支持 Boss 直聘。`SitePlugin` 是为了隔离 Boss 特定代码而保留的内部抽象，不是多站点产品能力。

这层边界负责四件事：

- Boss 域名识别。
- Boss 反调试规则。
- Boss HTML 注入。
- Boss 登录态业务操作与健康检查。

不要在 README、Skill、CLI 或发布说明中把它描述为已验证的多站点框架。若未来研究其他目标，应放在独立项目中完成验证，再决定是否复用这里的内部抽象。

## 目录职责

```text
sites/
├── _base.py
└── boss/
    ├── __init__.py
    ├── patches.py
    ├── operations.py
    └── injection.js
```

| 文件 | 职责 |
|---|---|
| `sites/_base.py` | `SitePlugin`、`JsPatch`、`HtmlInject`、`HealthCheckResult` 数据契约 |
| `sites/boss/__init__.py` | 组装 BossPlugin，发现当前 SEO/SPA bundle 并执行健康检查 |
| `sites/boss/patches.py` | Boss 反调试签名和替换策略 |
| `sites/boss/operations.py` | search、greet、聊天、字典和 token 调试操作 |
| `sites/boss/injection.js` | 暴露 iframe ABC，并注册 `gen_stoken` RPC |

`PLUGIN = BossPlugin()` 是 server 和 mitm addon 加载 Boss 能力的入口。

## 维护反调试规则

`JsPatch` 有两种模式：

```python
JsPatch(
    name="Bm",
    pattern=re.compile(r"function\s+Bm\s*\(\s*\)\s*\{..."),
    replacement_body="{}",
)

JsPatch(
    name="Rm",
    mode="sub",
    pattern=re.compile(r"function Rm\(\)\{"),
    replacement="function Rm(){return;",
)
```

- `mode="body"`：pattern 必须定位到函数声明和开括号。`core/patching.py` 用大括号配对替换完整函数体。
- `mode="sub"`：直接替换稳定表达式，适用于类方法入口、清屏包装器和内存炸弹。
- `spa_only=True`：只限制健康检查的候选范围；运行时仍会在所有 Boss JS 响应中应用能够匹配的规则。

更新规则时必须遵守：

1. 先运行 `python scripts/healthcheck.py boss`，确认具体缺失规则和当前 bundle。
2. 临时下载的 Boss JavaScript 只能放在项目 `tmp/boss-analysis/`。
3. 还原安全分支和惩罚分支语义，不能直接把条件改成 `false`。
4. 优先使用稳定方法名与副作用结构，不要只锚定短 minify 变量。
5. 运行 `python scripts/validate_boss_patches.py`，用运行时同一引擎实际改写并执行 Node 语法检查。
6. 登录后验证注入标记和 F12 行为，再运行只读 Boss 操作。

完整方法见 [`SKILL.md`](../SKILL.md) 与 [`BOSS_DEEP_DIVE.md`](BOSS_DEEP_DIVE.md)。

## 增加 Boss 业务操作

业务操作放在 `sites/boss/operations.py`，签名统一为：

```python
async def operation(sess: BrowserSession, **kwargs) -> dict:
    ...
```

请求由 `BrowserSession` 交给已登录的 Boss 页面执行：

```python
async def get_city_dictionary(sess: BrowserSession) -> dict:
    result = await sess.fetch(
        "https://www.zhipin.com/wapi/zpCommon/data/city.json",
        headers={
            "Accept": "application/json",
            "Referer": "https://www.zhipin.com/web/geek/jobs",
        },
    )
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error", "browser fetch failed")}
    data = json.loads(result.get("body", "{}"))
    code = data.get("code")
    return {
        "ok": code == 0,
        "code": code,
        "message": data.get("message"),
        "cities": data.get("zpData", {}),
    }
```

完成后将函数加入 `BOSS_OPERATIONS`。调用路径固定为：

```powershell
python cli.py op boss <operation> key=value
```

### 返回与持久化

- 浏览器 fetch 成功不等于 Boss 业务成功；业务成功应检查顶层 `code == 0`。
- 返回值含 `_persist="boss_jobs"` 时，`core/server.py` 会在 operation 返回后持久化。
- 批量 operation 必须显式返回 `items`，不能依赖内层函数的 `_persist` 被自动处理。
- `greet`、`greet_selected`、`auto_greet` 是真实副作用操作，测试前必须确认目标和数量。

## 维护 Boss 注入

`sites/boss/injection.js` 当前只承担 Boss 特有逻辑：

1. 扫描 iframe，把 `ABC` 暴露为 `window.__BOSS_ABC__`。
2. 在 `window.__MITMRPC_OPS__` 注册 `gen_stoken`。
3. 同时返回原始 token 和 URL 编码后的 `token_encoded`。

通用 `eval`、`cookie`、`fetch_url` 和轮询协议位于 `core/mitm_addon.py`，不要在 Boss 注入中复制。

新增注入逻辑时应：

- 使用唯一 marker 防止重复注入。
- 捕获跨域 iframe 访问异常。
- 避免覆盖页面已有全局对象。
- 明确它是生产数据路径还是仅用于逆向调试。

## 验证 Boss 边界

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'

# 单元回归
python -m unittest discover -s tests -p 'test_*.py' -v

# 当前 Boss bundle 签名
python scripts/healthcheck.py boss

# 真实 patch + Node 语法
python scripts/validate_boss_patches.py

# 查看唯一正式目标及其操作
python cli.py sites
```

启动完整链路并登录后：

```powershell
python cli.py rpc eval "JSON.stringify({rpc:!!window.__MITMRPC_LOADED__,boss:!!window.__BOSS_PLUGIN_LOADED__})"
python cli.py rpc cookie
python cli.py op boss list_cities
python cli.py op boss list_industries
python cli.py op boss list_chats
```

签名命中、Node 语法、注入标记、F12 存活和登录态业务成功是不同证据层级，报告时必须分开。

## 存储与 pipeline

存储后端和 pipeline 是 Boss 数据处理能力，不代表站点扩展能力。

Boss 当前常用表：

- `boss_jobs`
- `boss_greetings`
- `boss_chats`

过滤 Boss 职位示例：

```python
from pipelines import on


@on("record", table="boss_jobs")
def drop_internships(record):
    if "实习" in record.get("jobName", ""):
        return None
    return record
```

支持的事件：

- `record`：存储前触发，可通过 `table=...` 过滤。
- `capture`：mitm 捕获 Boss 业务请求后触发。
- `<operation>:after`：Boss operation 完成后触发，如 `search:after`、`greet:after`。

放入 `pipelines/` 后运行 `python cli.py pipeline reload` 重新加载。
