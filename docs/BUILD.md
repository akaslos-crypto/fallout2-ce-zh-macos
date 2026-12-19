# 安装、存档和排错

## 准备

请使用英文版 Fallout 2。已验证的是同一文件夹内含三个 DAT 的英文版数据。原版若有 `sound/music`，保留它，向导会复制其中的 ACM 音乐。选游戏文件夹，不要选应用图标。区分大小写的卷需要使用文中的小写 DAT 文件名。

安装工具需要 Apple Command Line Tools 的 clang、Python 3.9+ 和系统框架。在终端执行 `xcode-select --install` 可以请求安装。安装过程中保留终端和向导窗口。图形向导从随包源码在本机编译，生成的游戏应用使用本地签名，没有 Apple 开发者公证。请先核对来源与校验值。

## 离线安装

在 `Install.command` 旁新建 `sources` 文件夹，把下列原始下载文件放入其中。保留 ZIP 和 DMG，不要解压。若浏览器自动解压，请从下载记录找回原始文件。

| 保存的文件名 | 版本和来源 |
|---|---|
| `fallout2-ce-1.2.0.zip` | [CE v1.2.0 源码](https://github.com/alexbatalov/fallout2-ce/archive/refs/tags/v1.2.0.zip) |
| `FO2_UPU_TChinese-870bcaa.zip` | [NovaRain 的指定版本](https://github.com/NovaRain/FO2_UPU_TChinese/archive/870bcaa58c0d6a4ad46a0dd2da57540425e60ad2.zip) |
| `SDL2-2.30.11.dmg` | [SDL2 2.30.11](https://github.com/libsdl-org/SDL/releases/download/release-2.30.11/SDL2-2.30.11.dmg) |

ZIP 以文件名和各成员的内容校验。SDL2 磁盘映像使用 SHA-256。核对值记录在 [sources.py](../sources.py)。向导会自动补下载缺少的项目，严格离线可从项目根目录执行以下命令。把示例游戏目录换为自己电脑上的实际位置。

```sh
/usr/bin/python3 -B build.py --offline \
  --game "/Applications/Fallout 2" \
  --output "$HOME/Applications/Fallout 2 中文版"
```

可传入 `--sources` 指向其他素材目录，或用 `--jobs 2` 降低编译并发。命令行要求目标路径尚不存在。图形向导遇到同名文件夹会另建带编号的目录。

## 存档

游戏在应用旁的 `data/SAVEGAME/` 里读写。更换版本前退出游戏，备份整个 SAVEGAME 文件夹。想试用旧存档时，将某个完整的 `SLOT01` 等目录复制到新版本的空槽位，保留其中的地图和 proto 文件。只复制 SAVE.DAT 会丢失其他数据。请保留旧版，确认能正常读档后再决定是否迁移其他进度。

## 常见问题

| 现象 | 处理方式 |
|---|---|
| 双击 Install.command 时提示无法验证 | 先确认下载来自本项目的 GitHub Releases。在下载目录打开终端，运行 `shasum -a 256 fallout2-ce-zh-macos-v0.1.0.zip`，与同一版本的 SHA256SUMS.txt 对照。结果不符请停止安装。确认来源和内容后，也可在解压目录按上面的命令行方式安装。 |
| 找不到游戏数据 | 确认三份 DAT 在所选目录的第一层，游戏安装程序和磁盘映像本身不能直接用。 |
| 下载中断或校验失败 | 按上表手动取得指定版本。不要把 Windows 汉化安装程序或 RAR 改名为 ZIP。 |
| 无法自动挂载 SDL2 | 把上表指定的 DMG 放入 `sources`，双击挂载后保留磁盘窗口，再运行安装工具。若卷名与 SDL2 不同，也可将盘内的 `SDL2.framework` 和 `License.txt` 原样复制到 `sources/SDL2/`。保留原 DMG，安装工具会核对映像和复制内容。 |
| 启动后仍是英文 | 先看主菜单右下角是否有 CE 1.2.0 / ZH MOD。打开带 ZH 的应用。配置里的 language=english 用于匹配原版编号，请保留。 |
| 全屏黑边 | 默认内部画布为 800 × 500，按原比例显示。⌘ + 回车可切换窗口。 |
| 游戏没有音乐 | 核对原版的 sound/music 中是否有 ACM 文件。 |
| 发现字体、战斗或任务异常 | 记录地图、角色、上一操作和显示文字。若为安装故障，截取日志最后几行并遮去本机用户名。 |

## 项目自检

```sh
/usr/bin/python3 -B -m unittest discover -s tests -v
```

这些测试用临时文件验证目录保护、离线处理、来源校验、数据筛选等行为，无须提供游戏。实际游玩测试仍需合法游戏数据。
