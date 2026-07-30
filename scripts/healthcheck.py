"""Boss 反调试健康检查。

不依赖浏览器，发现当前 Boss bundle 后检查 patch 签名。
适合 cron 或 CI。

用法:
    python scripts/healthcheck.py
    python scripts/healthcheck.py boss
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sites.boss import PLUGIN


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "boss"
    if target != "boss":
        print(f"不支持目标: {target}；本项目只支持 boss")
        return 1

    bad = 0
    print(f"\n=== {PLUGIN.name} ===")
    rep = PLUGIN.health_check(lambda: None)
    checked = rep.detail.get("downloaded_urls") or rep.detail.get("checked_urls") or []
    if checked:
        print(f"  checked JS: {len(checked)}")
    for ok in rep.patches_ok:
        print(f"  ✅ {ok}")
    for miss in rep.patches_missing:
        print(f"  ❌ {miss}")
    if not rep.ok:
        bad += 1
        print()
        print(rep.fix_prompt)
    return 0 if bad == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
