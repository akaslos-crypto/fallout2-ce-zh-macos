# 辐射 2 · Mac 中文版

**Fallout 2 Community Edition 1.2.0　/　macOS　/　简体中文　/　v0.1.0 测试版**

想在 Mac 上把《辐射 2》从头再玩一遍。英文版能跑，换上中文文本却看不见字。于是我们给 CE 加了中文绘制和换行，把字库、界面、对白与字幕一起编进本机的应用。

<p align="center"><img src="docs/menu.png" width="800" alt="中文主菜单，右下角标注 CE 1.2.0 / ZH MOD"></p>

> Native macOS build kit for offline Simplified Chinese in Fallout 2 CE. Bring your own English game files. The installer builds a separate local copy. No game archives, save files or prebuilt font atlas are included.

## 开始玩

准备一份合法取得的英文原版、至少 1 GB 可用空间，以及装有 Apple 命令行工具的 Mac。**已在 Apple Silicon 测试**。目标系统为 macOS 12 及以上，需 Python 3.9 或更高版本。未实测 Intel Mac。

1. 解压整个 ZIP，双击 **Install.command**。第一次没有命令行工具时，在终端执行 `xcode-select --install`，安装完成后再打开。
2. 选择同时放着 `master.dat`、`critter.dat`、`patch000.dat` 的**文件夹**，点「开始安装」。向导会下载并核对 CE、SDL2 和社区汉化资源，随后在本机编译。也可[离线安装](docs/BUILD.md)。
3. 点「在访达中显示」，双击 **Fallout2-ZH.app**。默认全屏，按 **⌘ + 回车** 切换窗口。游玩时不需要联网，也不需要另装中文字库。

默认装到个人目录下的 `~/Applications/Fallout 2 中文版/`。请把应用、DAT 和 data 文件夹留在一起。原版目录不会被改写，旧存档不会自动复制。要迁移或备份请看[存档说明](docs/BUILD.md#存档)。

<details>
<summary>安装向导预览</summary>

<img src="docs/installer.png" width="688" alt="Mac 中文安装向导，选择原版目录和新版位置">

</details>

## 游戏内实拍

| 人物创建与特性卡 | 对话和选项 |
|---|---|
| [![人物创建](docs/character.png)](docs/character.png) | [![对白](docs/dialogue.png)](docs/dialogue.png) |
| **战斗记录与伤害数字** | **系统设置** |
| [![战斗日志](docs/combat.png)](docs/combat.png) | [![系统设置](docs/settings.png)](docs/settings.png) |

点图可看原尺寸。另有[预设人物简介](docs/premade.png)和[黄色人物卡细节](docs/card.png)。

## 改了哪些地方

- **正文和对白**　按原版消息编号匹配繁中译文，转为简体，再处理占位符、控制码和部分缺译。匹配失败的条目保留英文。
- **中文字库**　安装时用 macOS 的 Core Text 生成十种字号的点阵。游戏内按像素宽度排版，黄色纸卡和绿色显示器分别处理字的边缘。
- **界面与字幕**　复用汉化包中匹配的按钮和地图图像，保留原版的帧头和位置。按影片时间码加载中文台词。
- **实玩修复**　修正了神殿战斗结束回合时的一处崩溃，以及伤害数字在战斗栏换行时消失的问题。

在已测英文数据上生成 **66,595 条消息、82 份字幕文件、72 个界面图像文件**。这些是构建统计。仍有少量英文和繁体图像文字，尚未完成全流程通关测试。暂不保证大型模组、其他语言版或混装数据兼容。

遇到问题，欢迎在 Issues 里留下 Mac 芯片、系统版本、游戏来源版本、所在地图和触发步骤。附图前请遮住个人信息，无需上传游戏文件或存档。

## 来源与使用范围

感谢 [Alex Batalov 和 Fallout 2 CE 贡献者](https://github.com/alexbatalov/fallout2-ce)、英特卫的繁中译本、[NovaRain 的 FO2_UPU_TChinese](https://github.com/NovaRain/FO2_UPU_TChinese) 以及 [SDL](https://github.com/libsdl-org/SDL)。本项目负责 macOS 适配、简体转换、中文渲染和安装工具。仅使用匹配的汉化资源，不安装 UPU 的玩法脚本。

这是非官方、免费、非商业的改版。CE 源码及其修改遵循随附的 [Sustainable Use License 1.0](engine/LICENSE.md)，改动见 [Modified.txt](engine/Modified.txt)。游戏、译文、字体、截图中的游戏画面及相关商标归各自权利人所有。分享时请使用安装工具，生成后的游戏目录留给自己使用。
