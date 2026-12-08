#!/usr/bin/env python3
"""更新 config.json 里的 search.quark_cookie（夸克网盘 cookie）。

用途：P4/P5 之后搜索探测、转存、追更都直接用这份 cookie，不再回落到 qas。
cookie 过期时（表现为搜索结果全部「失效」、转存报分享解析失败），跑一次即可。

用法（在仓库根目录或任意位置执行）：

    python deploy/update-cookie.py                 # 从现有 qas 配置里抄一份（最省事）
    python deploy/update-cookie.py --string "..."  # 直接粘浏览器里复制的 cookie
    python deploy/update-cookie.py --check         # 只看当前配置有没有、指纹对不对
    python deploy/update-cookie.py --verify        # 改完顺便用夸克接口验证一次

要点：
- 只打印长度和 sha256 前 12 位指纹，绝不打印 cookie 本身，避免泄露到日志。
- 写文件时**原地覆写同一个 inode**，因此 lw:Users 属主和 docker-astrbot 的 ACL 全部保留
  （用临时文件 rename 会把 ACL 弄丢，别改成那样）。
- 改动前会在同目录留一份 config.json.bak.<时间戳>，回滚直接 mv 回去。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config.json"


def fingerprint(cookie: str) -> str:
    return hashlib.sha256(cookie.encode("utf-8")).hexdigest()[:12]


def load_config() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def from_qas(data: dict) -> str:
    sys.path.insert(0, str(ROOT))
    from csw.qas import QasClient

    qas = data.get("qas") or {}
    base, token = (qas.get("base_url") or ""), (qas.get("token") or "")
    if not (base and token):
        raise SystemExit("config.json 里没有可用的 qas.base_url / qas.token，请改用 --string 直接给 cookie")
    return QasClient(base, token).quark_cookie().strip()


def write_in_place(data: dict) -> None:
    """原地覆写 config.json：保留 inode → 属主与 ACL 不变。"""
    payload = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    backup = CONFIG.with_name(f"config.json.bak.{int(time.time())}")
    shutil.copy2(CONFIG, backup)  # copy2 连 xattr(ACL) 一起复制，可直接 mv 回滚

    with open(CONFIG, "r+b") as fh:
        fh.write(payload)
        fh.truncate()
        fh.flush()
        os.fsync(fh.fileno())
    print(f"备份：{backup.name}")


def verify(cookie: str) -> bool:
    sys.path.insert(0, str(ROOT))
    from csw.quark_drive import QuarkDrive

    drive = QuarkDrive(cookie)
    items = drive.list_dir("0")
    print(f"验证：根目录 {len(items)} 项，cookie 可用")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="更新 config.json 的 search.quark_cookie")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--string", help="直接给出 cookie 字符串")
    group.add_argument("--check", action="store_true", help="只检查现有配置")
    group.add_argument("--verify", action="store_true", help="只验证现有 cookie 是否可用")
    parser.add_argument("--from-qas", action="store_true", help="从 qas 取 cookie（默认行为）")
    args = parser.parse_args()

    if not CONFIG.exists():
        raise SystemExit(f"找不到配置文件：{CONFIG}")

    data = load_config()
    current = ((data.get("search") or {}).get("quark_cookie") or "").strip()

    if args.check:
        if not current:
            print("MISSING：search.quark_cookie 为空（仍在回落 qas）")
            return 1
        print(f"OK len={len(current)} sha={fingerprint(current)}")
        return 0

    if args.verify:
        if not current:
            print("MISSING：search.quark_cookie 为空，先用本脚本写入")
            return 1
        return 0 if verify(current) else 1

    cookie = (args.string or "").strip() or from_qas(data).strip()
    if not cookie:
        raise SystemExit("拿到的 cookie 是空的：qas 那边可能登录失效，改用 --string 手动粘贴")

    if cookie == current:
        print(f"UNCHANGED len={len(cookie)} sha={fingerprint(cookie)}")
    else:
        data.setdefault("search", {})["quark_cookie"] = cookie
        write_in_place(data)
        print(f"WROTE len={len(cookie)} sha={fingerprint(cookie)}")

    if args.from_qas or args.string:
        try:
            verify(cookie)
        except Exception as exc:  # 验证失败不删已写入的值，只提示
            print(f"验证未通过（值已写入）：{exc}")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
