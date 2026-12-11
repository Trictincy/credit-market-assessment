#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
credit-market-assessment / 提交到资料库云端页面

把本地改好的 data.js（可选再带 index.html）通过资料库的页面编辑事务提交上去。
每次提交都会让页面版本 +1，属于可回溯操作。

用法
  python3 publish.py --node-id pwjAfspgXbRwNukzb8791h --data data.js \
                     --message "周度更新 2026-12-04"
  python3 publish.py --node-id <id> --data data.js --html index.html   # 同时改渲染层

事务三步（顺序不能变）
  1. prepare_page_edit.py  拿到 work_dir 与 baseVersion，做并发/版本校验
  2. 把本地文件复制进 work_dir 的对应路径
  3. finalize_page_edit.py 先 --check-only 自检，通过后再带 --message 提交
"""

import argparse
import filecmp
import json
import os
import re
import shutil
import subprocess
import sys

LIB_CANDIDATES = [
    "/Applications/WorkBuddy.app/Contents/Resources/app.asar.unpacked/resources"
    "/plugins/workbuddy-builtin/skills/library/page",
    os.path.expanduser("~/.workbuddy/skills/library/page"),
]


def lib_dir():
    for p in LIB_CANDIDATES:
        if os.path.isfile(os.path.join(p, "prepare_page_edit.py")):
            return p
    raise SystemExit("找不到资料库 page 脚本目录，请确认 library skill 已安装")


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"命令失败：{' '.join(cmd)}\n{r.stdout}\n{r.stderr}")
    return r.stdout.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node-id", required=True)
    ap.add_argument("--data", required=True, help="本地 data.js 路径")
    ap.add_argument("--html", help="可选：同时提交 index.html（改渲染层时才用）")
    ap.add_argument("--message", default="")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    lib = lib_dir()
    sources = [("data.js", a.data)] + ([("index.html", a.html)] if a.html else [])

    cmd = [sys.executable, os.path.join(lib, "prepare_page_edit.py"),
           "--node-id", a.node_id]
    for p, _ in sources:
        cmd += ["--path", p]
    out = run(cmd)
    m = re.search(r"KS_PAGE_EDIT_PREPARED\s+(\{.*\})", out)
    if not m:
        raise SystemExit(f"prepare 输出无法解析：{out}")
    info = json.loads(m.group(1))
    work, base = info["work_dir"], info.get("baseVersion")
    print(f"事务 {info.get('transactionId')}  基线版本 {base}  工作目录 {work}")

    # 逐文件比对：prepare 已把云端现状铺到 work_dir，只有真正变了的才提交。
    # 不能因为某一个文件没变就整体放弃——多文件提交时这是常见情形。
    changed = []
    for p, src in sources:
        dst = os.path.join(work, p)
        if os.path.isfile(dst) and filecmp.cmp(src, dst, shallow=False):
            print(f"  {p} 无变化，跳过")
            continue
        shutil.copy(src, dst)
        changed.append(p)
        print(f"  写入 {p}（{os.path.getsize(src)} 字节）")

    if not changed:
        print("  全部产物无变化，无需提交。")
        return 0

    paths = changed
    check = [sys.executable, os.path.join(lib, "finalize_page_edit.py"),
             "--check-only", "--work-dir", work]
    for p in paths:
        check += ["--path", p]
    res = run(check)
    if '"error"' in res or res.startswith("{"):
        raise SystemExit(f"自检未通过：{res}")
    print(res or "  自检通过")

    commit = [sys.executable, os.path.join(lib, "finalize_page_edit.py"),
              "--work-dir", work]
    for p in paths:
        commit += ["--path", p]
    if a.message:
        commit += ["--message", a.message]

    if a.dry_run:
        print("[dry-run] 已通过自检，未提交")
        return 0

    print(run(commit))
    print(f"\n已提交。查看：https://www.workbuddy.cn/space/d/{a.node_id}")
    if not a.html:
        print("提示：本次只动了数据层。若页面此前已发布，需要重新发布才会对外可见。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
