# Lightbox：把一个文件夹的照片，拍成灯箱上的短片

[English](README.md) | **简体中文**

Lightbox 是一个开源命令行工具，把一个文件夹的照片变成一部 4K 视频：135 片条、中画幅、4×5 页片、彩色负片和装框幻灯片摆在灯箱上，由一台挂在导轨上的虚拟相机俯拍。它是给 Claude Code、Codex 这类 AI agent 用的。你给 agent 一个文件夹，它看图、编排、出片，全程在你自己的电脑上渲染。没有图形界面，没有时间线，也不上传照片。

拍照就够花心思了，放映的事，交给 Lightbox。

![十五张照片以 135、645、66、67 和 4×5 反转片的形式按真实比例摆在灯箱上](docs/light-table-film-formats.jpg)

## 开始用

把这句话发给你电脑上的 agent：

> 安装 https://github.com/fish2lab/lightbox ，按它的 AGENTS.md 做，然后把「我的照片文件夹」做成视频。

它会装好依赖和 Skill，问一次片头、署名和图注怎么写，然后把 mp4 交给你。之后只要说「把这个文件夹做成视频」，还可以补一句「竖屏」「用这首歌」「做成负片」。

不用 agent 也行：

```sh
git clone https://github.com/fish2lab/lightbox && cd lightbox
./install.sh          # Windows: powershell -ExecutionPolicy Bypass -File install.ps1
lightbox make ~/Pictures/trip --title "旅行"
```

## 能做什么

| | |
| --- | --- |
| ![agent 在六张照片里标出反复出现的伞、提琴和玩偶，并连线](docs/agent-finds-matching-subjects.jpg) **找线索**：agent 看图，找不同照片里的同一样东西 | ![匹配转场：夜里的伞和公园里的伞在画面上位置、大小相同](docs/match-cut-umbrella.jpg) **顺着线索转场**：换照片时，主体的位置和大小不变 |
| ![彩色负片扫描件，已减去橙色色罩，还没有翻转](docs/colour-negative-inversion.jpg) **彩色负片去色罩**：在密度上减去色罩，再把明暗翻过来，真实扫描件也能用 | ![放大镜压在 4×5 页片上，放大猫的脸](docs/loupe-4x5-sheet-film.jpg) **放大镜**：逐光线计算 |
| ![135 片边印着光圈、快门和日期，67 片边印着机身、镜头和胶卷](docs/film-edge-exif.jpg) **片边的字是真的**：数码照片取自 EXIF，胶片照片听你说 | ![灰色塑料幻灯片夹里的 135 反转片](docs/slide-mount.jpg) **幻灯片夹**：画面由灯从背后打透 |

不想要效果，就用 `--surface white`，每张照片四周留白，像装裱过一样：

![一张照片，四周是宽白边](docs/photo-on-white.jpg)

## 画幅

所有画幅用同一把尺子，4×5 的面积真的是 135 的十一倍左右。

| 画幅 | 画面 | 默认给谁 |
| --- | --- | --- |
| 135 | 24 × 36 mm | 3:2 的照片 |
| 645 | 56 × 42 mm | 4:3，包括 44×33 数码中画幅 |
| 66 | 56 × 56 mm | 方图 |
| 67 | 56 × 69 mm | 5:4 |
| 69 | 56 × 84 mm | 需要指定 |
| 4×5 | 约 94 × 119 mm | 需要指定 |

每张照片都可以单独指定画幅，这时会围着人脸和主体裁到对应片窗；不指定就保持完整。

## 命令

```sh
lightbox look ~/Pictures/trip            # 接触表，加一份写好的 plan.json
lightbox sheet out/trip/plan.json        # 几秒出分镜图
lightbox render out/trip/plan.json       # 4K 成片，--size 1080 更小
lightbox grid out/trip/plan.json 6 9     # 给照片画上格子，方便读位置
lightbox reel a.json b.json --music 曲子.wav --out 片子.mp4
lightbox invert ~/Scans                  # 单独用：彩色负片去色罩
```

`plan.json` 每个字段都有默认值，完整写法见 [SKILL.md](skills/lightbox/SKILL.md)。

## 怎么分工

- **程序**负责量：色彩管理、EXIF、人脸、清晰度、场景、近似重复、音乐节拍。
- **Agent** 负责看：先后顺序，哪几张该放在一起，眼睛该看哪里。它只改一份很小的 JSON，出片前先看分镜。
- **审美写在默认值里**：[`style.py`](lightbox/style.py) 和 [`motion.py`](lightbox/motion.py)，什么都不填也成立。

## 速度

画面从 GPU 直接进硬件编码器，中间帧不落盘。M5 Pro 上，一部 132 秒的 4K 片约用 101 秒，峰值内存约 2.1 GB。没有可用 GPU 时退回 CPU，画面一致，只是慢。

## 常见问题

**照片会上传吗？** Lightbox 工作时不联网，照片在本机读取和渲染。你的 agent 看接触表时，可能会把它发给自己的模型服务商。

**只拍数码能用吗？** 能。数码照片可以做成胶片的样子，也可以直接放在白底上。扫描的负片会自动识别并去色罩。

**支持哪些格式？** 画面比例 16:9、9:16、1:1、4:5、3:4、4:3、21:9，最高 4K，24 到 60 fps，输出 H.264 mp4。输入 JPEG、PNG、WebP、TIFF、HEIC。

**支持哪些系统？** 在 Apple 芯片的 macOS 上开发和测试。Windows 和 Linux 有安装脚本，但还没测过，欢迎反馈。

**和普通的电子相册有什么不同？** 胶片、片夹和放大镜都按真实尺寸放在有透视和景深的镜头下，剪辑由看得见照片的 agent 来做。

## 许可

代码 [MIT](LICENSE)。字体为 SIL OFL 1.1：[Cormorant Garamond](assets/fonts/OFL-CormorantGaramond.txt)（改动：默认使用等高数字）和 [IBM Plex Mono](assets/fonts/OFL-IBMPlexMono.txt)。人脸检测模型 [YuNet](assets/models/LICENSE-YuNet.txt) 为 MIT。`docs/` 里的照片归作者所有，不在 MIT 许可之内。
