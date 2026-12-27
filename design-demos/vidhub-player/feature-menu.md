# VidHub 功能全景与 CloudSaver 开发测试选择菜单

> 解析范围：VidHub 3.0.5(332) 未加固的 AndroidManifest、resources.arsc（1667 条字符串）、358 个布局、控件 ID、原生 `.so` 清单与公开上游内核（libVLC / mpv / FFmpeg）。
> **未解网易盾、未提取受保护 dex 业务代码**；每项均标注可核验证据锚点，便于逐项复核。
> 用法：从中选一个编号（如 `F06`），我在 CloudSaver 侧按「最小闭环」实现并做本地开发测试（不改 App 源码前先报备方案，不推真机、不打包发版）。

---

## 模块 A · 播放手势与基础控制

| 编号 | 功能 | VidHub 证据锚点 | CloudSaver 落地层 | 开发测试最小闭环 |
| --- | --- | --- | --- | --- |
| **F01** | 播放/暂停 + 进度拖拽 + 时间显示切换 | `video_player_controller.xml`：`btn_play_pause`、`progress_indicator`(SkipMarkerSeekBar, max=10000)、`text_left_time`、`text_right_time` | RN + 播放内核 | 载入视频后播放/暂停、拖动进度跳转、左侧当前/剩余时间切换 |
| **F02** | 双击中央暂停 / 双击两侧快退快进（间隔可设 1–60s） | `settings_playerui_double_tap_jump`、`player_osd_fast_forward=+%1$ds`、`player_osd_rewind=-%1$ds`、`settings_playback_forward_interval`、`settings_playback_rewind_interval` | RN 手势层 + OSD | 双击中区暂停、双击左/右侧 ±10s 并弹出 OSD，间隔可配置 |
| **F03** | 长按临时倍速（2x–8x）+ 始终记住倍速 | `settings_playback_long_press_speed`、`player_osd_long_press_speed_playing`、`long_press_speed_btn`、`popup_play_speed.xml`、`settings_playback_speed_remember` | RN 手势层 + 倍速弹窗 | 长按升到设定倍速、松开恢复；弹窗自定义倍速并持久化 |
| **F04** | 左半屏上下滑调亮度 / 右半屏上下滑调音量 | `brightness_change`、`volume_change`、`brightness_change_popup`、`volume_change_popup`、`title_brightness` | RN 手势层 + 原生亮度/音量 | 左滑改屏幕亮度、右滑改媒体音量，带浮层进度条反馈 |
| **F05** | 手势锁定 / 屏幕方向切换 | `btn_lock`、`btn_video_lock`、`btn_screen_rotation` | RN 控制层 | 锁定后屏蔽全部手势仅留解锁钮；旋转按钮切换横竖屏 |
| **F06** | 跳过片头片尾（自动 + 手动 + 自定义起止） | `skip_intro_btn`、`skip_end_btn`、`auto_skip_toggle`、`tv_auto_skip_intro`、`tv_auto_skip_end`、`edit_skip_intro`、`edit_skip_end`、`use_current_intro_time_btn` | RN 控制层 + 进度条标记 | 手动跳过片头/片尾按钮；开关自动跳过；进度条标出片头片尾区间 |
| **F07** | 续播询问（Resume / Replay / Ask） | `Resume_Play_Alert_Title`、`Resume_Play_Alert_Action_Resume|Replay`、`settings_resume_play_type_*`、`media_item_detail_btn_played_progress` | RN + 播放进度存储 | 重新打开影片时按上次进度弹「续播/重播」，并回写播放进度 |
| **F08** | 画中画（手动 + 自动切换） | `btn_pip`、`settings_playback_auto_enter_pip` | 原生 PiP 模块 | 点按钮进入小窗；退后台自动进入画中画（可开关） |
| **F09** | 顶栏信息条：Wi-Fi + 实时网速 + 时钟 + 电量 | `video_player_toolbar.xml`：`iv_wifi_indicator`、`speed_text`、`textClock`、`battery_meter_view` | RN 信息条 | 播放时显示实时拉流速率、时钟、电量 |

## 模块 B · 画面

| 编号 | 功能 | VidHub 证据锚点 | CloudSaver 落地层 | 开发测试最小闭环 |
| --- | --- | --- | --- | --- |
| **F10** | 画面比例（默认 / 拉伸 / 填充） | `aspect_toggle_group`、`ratio_default`、`ratio_stretch`、`ratio_filling`、`title_aspect_ratio` | RN + 内核渲染缩放 | 三档切换 object-fit，画面即时生效 |
| **F11** | 色彩均衡 5 项（亮度/对比度/饱和度/色相/伽马 + 复位） | `video_player_color_equalizer.xml`：`slider_brightness|contrast|saturation|hue|gamma`、`btn_reset_*`、`title_color_equalizer` | 内核渲染滤镜 / RN 滤镜 | 5 滑块实时调色，单项与整体复位 |
| **F12** | 硬件加速 / 杜比视界硬解开关 | `settings_playback_hardware_acceleration*`、`settings_player_hardware_acceleration_dolby`、`settings_playback_auto_deinterlance` | 原生内核配置 | 硬解/软解切换，说明兼容性与画质权衡 |

## 模块 C · 音频与字幕

| 编号 | 功能 | VidHub 证据锚点 | CloudSaver 落地层 | 开发测试最小闭环 |
| --- | --- | --- | --- | --- |
| **F13** | 音轨 / 声道 / 音频延迟 / 音频直通 | `fragment_player_settings_audio.xml`、`btn_audio_track`、`btn_audio_channel`、`edit_audio_delay`、`settings_player_audio_passthrough` | 内核音轨 API | 多音轨切换、声道选择、延迟 ±ms 微调 |
| **F14** | 内置/外置字幕自动加载（同名 / 全部 / 关闭） | `settings_subtitle_auto_load_internal_subtitle*`、`settings_subtitle_auto_load_external_subtitle*`、`Subtitle_Empty_Internal_Title` | 内核字幕轨道 | 自动挂载同名外置字幕，可选全部/关闭 |
| **F15** | 主字幕 + 副字幕 + 样式调节（字号/位置/颜色/边框/ASS 覆盖） | `fragment_player_settings_subtitle.xml`、`video_player_subtitle_style.xml`、`btn_main_subtitle`、`btn_secondary_subtitle`、`slider_sub_scale`、`slider_sub_pos`、`btn_font_color`、`switch_overwrite_ass_style` | RN 字幕渲染 + 内核 | 双字幕同时显示、字幕延迟、样式自定义 |
| **F16** | 在线字幕搜索（Assrt / OpenSubtitles / SubHD，精确/关键词） | `subtitle_search_popup.xml`、`activity_online_subtitle_pick.xml`、`subtitle_source_assrt|open_subtitles|subhd`、`subtitle_search_mode_exact|keyword` | 后端字幕抓取 + RN 列表 | 按片名搜字幕、选来源/语言、下载并挂载 |

## 模块 D · 网络与拉流（与 CloudSaver 后端强相关）

| 编号 | 功能 | VidHub 证据锚点 | CloudSaver 落地层 | 开发测试最小闭环 |
| --- | --- | --- | --- | --- |
| **F17** | 磁盘缓存（默认 512 MB，可设时长） | `settings_playback_cache_to_disk`、`settings_playback_cache_size`、`settings_playback_cache_duration`、`settings_playback_vlc_disk_cache_desc` | 内核缓存 / 后端代理 | 开启磁盘缓存、限制大小与时长，高码率下验证卡顿改善 |
| **F18** | 云盘画质切换（最高分辨率流 / 原文件） + 302 转码 | `settings_playback_resolution_high|orignal`、`settings_use_doopoo_player`、`settings_player_core_vlc_desc` | 后端 WebDAV 并发3分片 + 302 开关 | 在「原画质并发分片」与「302 转码流」间切换并对比流畅度 |
| **F19** | 蜂窝网络提醒 + 播放失败细分提示 | `alert_message_use_cellular_data`、`Player_Playback_Failed*`（文件不存在/源失效/Token 过期/格式不支持/解码失败） | RN 提示层 | 流量网络弹确认；按失败类型给出对应文案与重试 |
| **F20** | 播放队列（自动下一集/连播/循环/随机/播放列表 + 前台保活） | `settings_playback_play_continuously`、`tv_playback_order_loop|shuffle`、`playlist_popup.xml`、`KeepPlayingService`、`FOREGROUND_SERVICE_MEDIA_PLAYBACK` | RN 队列 + 原生前台服务 | 播完自动下一集、循环/随机、后台播放不被杀 |

## 模块 E · 扩展能力

| 编号 | 功能 | VidHub 证据锚点 | CloudSaver 落地层 | 开发测试最小闭环 |
| --- | --- | --- | --- | --- |
| **F21** | 截图 / GIF 录屏 | `btn_screenshot`、`btn_gif`、`view_capture_image.xml` | 内核帧抓取 + RN 预览 | 截当前帧保存；短暂录屏生成 GIF |
| **F22** | 投屏（DLNA / Chromecast / AirPlay） | `btn_mirror`、`mirror_cast_*`、`media_item_detail_cast_job_*` | 原生投屏 SDK | 发现局域网设备并推送播放 |
| **F23** | 章节 / 剧集分季分集展示 | `btn_chapter`、`media_episode_grid_item.xml`、`mediacenter_displaymediaitem_tvseason*` | RN 列表 | 按季/集展示并一键连播整季 |

---

## 推荐的开发测试切入顺序

1. **先做 F06（跳过片头片尾）或 F03（长按倍速）**：纯 RN 层即可闭环，与内核解耦，验证成本低，且 `player-prototype.html` 已实现可交互版本，可直接对照。
2. **再做 F01 + F02 + F04 + F09**：构成完整手势与信息条体验，是"自研播放器"最核心的感知层。
3. **内核接入时**再联动 F10/F13/F14/F18，与后端既有 WebDAV 拉流对接。

> 提示：原型 `design-demos/vidhub-player/player-prototype.html` 已内置 F01–F06、F08、F09、F10、F11、F15、F18 的可交互演示，可直接作为选定功能的视觉与交互基准。

请回复一个编号（可多选），我按「先报备方案 → 实现 → 本地验证」推进，不推真机、不擅自发版。
