#!/bin/zsh -f
set -eu
root="${0:A:h}"
cd -P -- "$root"
root="$PWD"

fail() {
  print -u2 -r -- "$1"
  if [[ -t 0 ]]; then
    read -r '?按回车键退出。' || true
  fi
  exit 1
}

[[ -f "$root/installer/Launcher.m" && -f "$root/build.py" ]] ||
  fail '没有找到完整的安装文件。请先解压整个项目，再双击 Install.command。'
if ! /usr/bin/xcode-select -p >/dev/null 2>&1 ||
   ! /usr/bin/xcrun --find clang >/dev/null 2>&1 ||
   ! /usr/bin/xcrun --show-sdk-path >/dev/null 2>&1 ||
   ! /usr/bin/python3 --version >/dev/null 2>&1; then
  fail '请先在终端运行 xcode-select --install 来安装 Apple 命令行工具，完成后重新打开这个文件。'
fi

stage=$(/usr/bin/mktemp -d "${TMPDIR:-/tmp}/f2zh.XXXXXXXX") || fail '无法创建临时目录。'
cleanup() {
  /bin/rm -f -- "$stage/Launcher"
  /bin/rmdir -- "$stage" 2>/dev/null || true
}
trap cleanup EXIT
print '正在准备《辐射 2》中文安装向导。安装期间请保留此窗口。'
/usr/bin/clang -fobjc-arc -O2 -framework Cocoa -mmacosx-version-min=12.0 \
  "$root/installer/Launcher.m" -o "$stage/Launcher" || fail '编译安装向导失败。请查看上方的错误信息。'
"$stage/Launcher" "$root" || fail '安装向导意外退出。请查看上方的错误信息。'
