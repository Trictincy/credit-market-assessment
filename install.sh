#!/usr/bin/env bash
# credit-market-assessment 安装脚本
# 用法:
#   bash install.sh                    # 装到 ~/.workbuddy/skills/
#   bash install.sh --force            # 覆盖已存在的版本
#   WORKBUDDY_SKILLS_DIR=... bash install.sh
#   已在 clone 出来的仓库里时，直接用本地文件安装，不重复下载
set -euo pipefail

OWNER="Trictincy"
REPO="credit-market-assessment"
TARGET="credit-market-assessment"
SKILLS_DIR="${WORKBUDDY_SKILLS_DIR:-$HOME/.workbuddy/skills}"

FORCE=0
for arg in "$@"; do
  case "$arg" in
    --force) FORCE=1 ;;
    -h|--help)
      sed -n '2,7p' "$0" | sed 's/^# \{0,1\}//'
      exit 0 ;;
    *)
      echo "未知参数: $arg" >&2
      exit 2 ;;
  esac
done

say() { printf '%s\n' "$*"; }
die() { printf '错误: %s\n' "$*" >&2; exit 1; }

DEST="$SKILLS_DIR/$TARGET"
SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

command -v python3 >/dev/null 2>&1 || say "提示: 未找到 python3，运行本技能需要 Python 3.9+"

say "技能目录: ${SKILLS_DIR}"

if [ -f "$DEST/SKILL.md" ] && [ "$FORCE" -eq 0 ]; then
  die "${TARGET} 已存在，加 --force 覆盖"
fi

TMP=""
cleanup() { [ -n "$TMP" ] && rm -rf "$TMP"; }
trap cleanup EXIT

if [ -f "$SELF_DIR/SKILL.md" ]; then
  # 本地安装：脚本本身就在仓库根目录
  say "从本地目录安装: ${SELF_DIR}"
  SRC="$SELF_DIR"
else
  # 远程安装：拉 main 分支压缩包
  command -v curl >/dev/null 2>&1 || die "需要 curl"
  command -v tar  >/dev/null 2>&1 || die "需要 tar"
  TMP="$(mktemp -d)"
  say "下载 ${OWNER}/${REPO} ..."
  curl -fsSL "https://github.com/${OWNER}/${REPO}/archive/refs/heads/main.tar.gz" \
    -o "$TMP/src.tar.gz" || die "下载失败，检查网络或仓库地址"
  tar xzf "$TMP/src.tar.gz" -C "$TMP" || die "解压失败"
  SRC="$TMP/${REPO}-main"
  [ -d "$SRC" ] || die "压缩包结构异常，未找到 ${REPO}-main"
fi

[ -f "$SRC/SKILL.md" ] || die "源目录里没有 SKILL.md，安装中止"

mkdir -p "$SKILLS_DIR"
rm -rf "$DEST"
cp -R "$SRC" "$DEST"
# 仓库自身的 git 元数据、安装脚本不进入技能目录
rm -rf "$DEST/.git" "$DEST/install.sh" "$DEST/.gitignore" "$DEST/README.md"
find "$DEST" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
chmod +x "$DEST/scripts/"*.py 2>/dev/null || true

say "已安装 -> ${DEST}"

# 结构自检：有官方校验脚本就用它，没有就退化成检查必需文件
VALIDATOR="/Applications/WorkBuddy.app/Contents/Resources/app.asar.unpacked/resources/plugins/workbuddy-builtin/skills/skill-creator/scripts/quick_validate.py"
if [ -f "$VALIDATOR" ] && command -v python3 >/dev/null 2>&1; then
  if python3 "$VALIDATOR" "$DEST" >/dev/null 2>&1; then
    say "结构自检: 通过"
  else
    say "结构自检: 未通过，请手动检查 ${DEST}"
  fi
fi

for f in SKILL.md scripts/fetch_weekly.py scripts/apply_week.py scripts/score.py \
         assets/index.html assets/data.template.js; do
  [ -f "$DEST/$f" ] || die "缺少必需文件: $f"
done
say "必需文件: 齐全"

cat <<'NEXT'

下一步
  1. 建工作目录（放你自己的 data.js，不要放在技能目录里）
       mkdir -p ~/credit-cm
       cp ~/.workbuddy/skills/credit-market-assessment/assets/data.template.js ~/credit-cm/data.js

  2. 试跑一次取数
       cd ~/credit-cm
       python3 ~/.workbuddy/skills/credit-market-assessment/scripts/fetch_weekly.py \
               --prev-data data.js --debug

  3. 看板：把 assets/index.html 与你的 data.js 放同一目录，用浏览器打开

  4. 在 WorkBuddy 里说「更新信贷看板」即可触发本技能
NEXT
