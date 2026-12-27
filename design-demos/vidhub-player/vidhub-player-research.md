# VidHub 安卓版播放器逆向调研 & CloudSaver 自研播放器经验映射

> 样本：`vidhub-universal-release.apk`（官网 `download.dacall.ai` 公开包，214,437,760 B）
> 包名 `com.oumi.utility.media.hub` · versionName `3.0.5` · versionCode `332` · minSdk 28 / targetSdk 35 / compileSdk 36
> 分析方式：`apktool` + `jadx` + `aapt2` + 原生 `.so` 与资源层静态解析；未安装、未推真机

---

## 1. 结论先行

1. **VidHub 的"双引擎 / 2.0 核心"= libVLC + mpv 双内核，底层共享一整套 FFmpeg**。arm64 下 `libvlc.so` 43.26 MB、`libmpv.so` 12.18 MB，配 `libavcodec / libavformat / libavfilter / libavutil / libswscale / libswresample / libavdevice`；布局 `activity_video_play.xml` 同时挂载 `com.omi.omimpv.MPVView` 与 `org.videolan.libvlc.util.VLCVideoLayout`，运行时按场景切换。这是它能覆盖 ISO 原盘、杜比视界、AV1、全格式与色彩均衡的根本原因。
2. **业务 Java 源码被网易易盾加固**，`classes.dex` 仅 30 个壳类（`com.netease.nis.wrapper` + `libnesec.so` 运行时解密真实 dex），静态反编译拿不到业务逻辑。但 **AndroidManifest 与 resources.arsc / layout / strings 未加固**，已完整提取出播放器界面结构、控件体系与全部功能文案——这些正是本次"找经验"最直接的素材。
3. **对 CloudSaver 的建议**：不必一上来照搬 43 MB 的 VLC 双引擎。后端已有 WebDAV 并发分片 + 302 转码流，先用轻量方案（ExoPlayer/Media3 系）把 **VidHub 已验证的手势矩阵 + OSD + 设置项 + 续播/跳过片头尾** 在 RN 层复刻，即可覆盖约 80% 观影体验；ISO/杜比视界等重需求留作后续原生内核选项。

---

## 2. 播放内核证据链

| 证据 | 内容 |
| --- | --- |
| 原生库 arm64 | `libvlc.so` 43,260,928 B · `libmpv.so` 12,184,488 B · `libvlcjni.so` 98,728 B · `libplayer.so` 35,104 B |
| FFmpeg 套件 | `libavcodec.so` 12,115,792 B · `libavfilter.so` 4,239,360 B · `libavformat.so` 2,878,568 B · `libswscale.so` 1,125,992 B · `libavutil.so` 729,768 B · `libswresample.so` · `libavdevice.so` |
| VLC 资产 | `assets/lua/playlist/*`、`assets/lua/meta/*`、`assets/lua/modules/*`、`assets/hrtfs/*.sofa`（空间音频） |
| 布局实锤 | `activity_video_play.xml` 含 `mpv_video_view`（`com.omi.omimpv.MPVView`）+ `vlc_video_layout`（`org.videolan.libvlc.util.VLCVideoLayout`） |
| Surface 结构 | `vlc_video_layout.xml`：`ViewStub` 分别 inflate `surface_view` / `texture_view`，另有独立 1dp 字幕 surface |
| 文案实锤 | `settings_player_core = Playback Engine 2.0`；`settings_player_core_vlc_desc = More powerful decoding, supports ISO and Dolby Vision…` |
| 前台保活 | `KeepPlayingService` + `FOREGROUND_SERVICE_MEDIA_PLAYBACK`；另有 `KeepDownloadingService` |
| 字幕组件 | `com.example.omisubtitlemanager.subhd.archive.SubHdArchiveService`（独立字幕/SubHD 服务） |

---

## 3. VidHub 播放器交互范式（可直接借鉴）

### 3.1 手势矩阵
| 手势 | 行为 | 证据 |
| --- | --- | --- |
| 单击画面 | 显隐控制栏（自动隐藏间隔可设） | `settings_playerui_hide`、`control_panel` |
| 双击画面中央 | 暂停/继续 | `player_osd_paused`、`player_osd_resumed` |
| 双击画面左/右侧 | 快退/快进（间隔 1–60s 可设） | `settings_playerui_double_tap_jump`、`player_osd_fast_forward = +%1$ds`、`player_osd_rewind = -%1$ds` |
| 左半屏上下滑 | 调节亮度 | `brightness_change`、`brightness_change_popup`、`title_brightness` |
| 右半屏上下滑 | 调节音量 | `volume_change`、`volume_change_popup` |
| 横向拖动 | 进度跳转（带实时预览） | `progress_change`、`progress_change_popup` |
| 长按 | 临时倍速（2x–8x 可调，记住倍速） | `settings_playback_long_press_speed`、`player_osd_long_press_speed_playing = Playing at %1$sX speed`、`long_press_speed_btn` |
| 左侧按钮 | 锁定手势 / 屏幕旋转 | `btn_lock`、`btn_screen_rotation` |
| 右侧按钮 | 截图 / GIF / 画中画 | `btn_screenshot`、`btn_gif`、`btn_pip` |

### 3.2 控制栏与信息条
- **顶栏信息条**（`video_player_toolbar.xml`）：Wi-Fi 图标 + 实时网速 `speed_text` + 时钟 `textClock` + 电量 `battery_meter_view`；第二行：返回、片名跑马灯、投屏 `btn_mirror`、更多 `btn_more`。
- **底部控制条**（`video_player_controller.xml`）：`SkipMarkerSeekBar` 进度条（`max=10000`，可标片头片尾区间）+ 当前/剩余时间可切换；左侧播放列表/章节/版本，中间 上一集·快退·播放暂停·快进·下一集，右侧 倍速 `1.0x`·字幕·画面比例。
- **OSD 浮层**（`player_osd_popup.xml`）：居中胶囊 `osd_label`，用于快进秒数、暂停、倍速提示。

### 3.3 设置与能力清单
- **画面**：比例（默认/拉伸/填充 `ratio_default|stretch|filling`）、色彩均衡 5 项（亮度/对比度/饱和度/色相/伽马，带复位）、硬件加速 / 杜比视界硬解开关、自动去隔行、自动进入画中画、默认横屏。
- **片头片尾**：自动跳过、自定义起止时间、`使用当前时间`、`恢复默认比例`；独立 `skip_intro_btn` / `skip_end_btn` / `tv_auto_skip_intro` / `tv_auto_skip_end` 按钮。
- **音频**：音轨、声道（单声道/立体声）、音频延迟微调、音频直通、默认音轨语言、音频硬解。
- **字幕**：主字幕 + 副字幕、内置/外置自动加载（同名/全部）、在线字幕搜索（精确/关键词，来源 Assrt / OpenSubtitles / SubHD）、字幕延迟/字号/位置/字体色/边框色/边框宽度/ASS 样式覆盖。
- **网络与缓存**：磁盘缓存开关（默认 512 MB，可设时长，官方建议高码率或网络不稳时开启）、云盘播放画质（最高分辨率流 / 原文件）、蜂窝网络切换提醒、续播询问（Resume / Replay / Ask）、播放失败细分提示（文件不存在 / 源失效 / Token 过期 / 格式不支持 / 解码失败）。
- **播放队列**：自动下一集、连播、循环/随机、播放列表、播放进度续播、前台服务保活。

---

## 4. 对 CloudSaver 自研播放器的映射建议

| 维度 | VidHub 做法 | CloudSaver 建议 | 权衡 |
| --- | --- | --- | --- |
| 内核 | VLC + mpv 双引擎 + FFmpeg 全套，43+12 MB | **MVP 用 ExoPlayer/Media3（react-native-video 或原生模块）**；ISO/杜比视界作为后续可选原生内核 | 体积与开发量差一个量级；现有 WebDAV 分片 + 302 转码流用 Media3 足够 |
| 拉流 | 直连 WebDAV/网盘，磁盘缓存 512 MB | 复用现有后端：`_PART_CONCURRENCY=3` 并发分片 + 302 转码开关；播放器侧需支持自定义 Header（WebDAV 凭据）、Range、超时重试、实时网速、失败自动降级 | 与 VidHub 的"云盘画质切换 + 磁盘缓存"思路同构 |
| 交互 | 上述手势矩阵 + OSD | **RN 层完整复刻**（单击/双击/左右滑亮度音量/横拖进度/长按倍速/锁定/跳过片头尾） | 交互体验是感知最强的部分，与内核解耦，可独立先做 |
| 视觉 | 纯黑沉浸式 + 白色半透控件 | 沿用 CloudSaver 视觉语言：毛玻璃顶栏 + 橙色强调（`#FF9D3D→#FF6F0F`），与 VidHub 形成差异化 | 保持品牌一致性 |
| 能力取舍 | 全格式/ISO/杜比/HRTF/在线字幕 | 首版聚焦：播放/暂停/进度/倍速/亮度音量/锁定/字幕/音轨/比例/跳过片头尾/续播/网速显示；在线字幕、色彩均衡、画中画、投屏列二期 | 先闭环核心观影链路 |

---

## 5. 本次交付

- 可交互 HTML 动效原型：`design-demos/vidhub-player/player-prototype.html`（含完整手势矩阵、OSD、设置面板、跳过片头尾、倍速弹窗、网速/时钟/电量信息条）
- 按项目硬约束：本原型经你逐项确认后，才允许移植 RN / 本地打包；不擅自推真机、不擅自发版。

## 6. 局限说明

- 网易易盾加固导致业务 Java 代码不可静态读取，本文关于"内部实现逻辑"的推断仅基于原生库清单、清单组件、布局与字符串资源，未做动态脱壳（需真机/模拟器运行 dump，本轮按规矩未执行）。
- 字符串资源为英文（`values/strings.xml` 默认英文），中文文案在 `values-zh-rCN/`，语义一致。
