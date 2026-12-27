// PlayerScreen.tsx —— 自研播放器 · react-native-video(ExoPlayer/Media3) 内核 + F01–F09 全量手势矩阵
// 片源: 本机 WebDAV(/dav) + 登录会话派生 Basic 凭据, 或手填完整 http(s) 直链。
// 交互基准: design-demos/vidhub-player/player-gestures-f01-f09.html
// 手势优先级: 锁定拦截 > 450ms 长按临时倍速 / 位移主轴(纵向亮度音量·横向进度) > 280ms 双击(1/3 分区) > 单击显隐控制栏
// 所有 seek(进度条/拖拽/双击/F06 自动与手动/续播) 统一走 seekTo()，并用 pendingSeek 收敛窗口防止时间回跳与重复 OSD。
import React, {useCallback, useEffect, useRef, useState} from 'react';
import {
  AppState,
  Modal,
  PanResponder,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import type {DimensionValue} from 'react-native';
import {useNavigation} from '@react-navigation/native';
import Video from 'react-native-video';
import {api} from '../api';
import {PlayerNative} from '../native/PlayerNative';
import {
  applyBrightnessDelta,
  applyVolumeDelta,
  classifyAxis,
  classifyTapZone,
  DOUBLE_TAP_MS,
  doubleTapAction,
  GestureAxis,
  isDoubleTap,
  LONG_PRESS_MS,
  MOVE_THRESHOLD,
  shouldAcceptProgress,
  swipeSideFor,
  SwipeSide,
} from '../player/gestureLogic';
import {
  batteryLabel,
  computeRxBytesPerSec,
  DeviceStatus,
  formatClock,
  formatSpeed,
  wifiLabel,
} from '../player/infoBar';
import {
  clampHoldRate,
  clampJumpSeconds,
  clampRate,
  DEFAULT_PLAYER_PREFS,
  formatRate,
  normalizePrefs,
  PlayerPrefs,
  ResumePolicy,
  SPEED_OPTIONS,
  TimeMode,
} from '../player/preferences';
import {loadPlayerPrefs, savePlayerPrefs} from '../player/prefsStore';
import {
  AudioChannelPref, AvPrefs, buildTextTracks, classifyPlaybackError, clampAudioDelay,
  cueAtTime, DEFAULT_AV_PREFS, MediaSubtitleTrack, normalizeAvPrefs,
  parseSubtitleCues, pickOverlaySub, ratioToResizeMode,
  resolveNativeTextIndex, selectTrackByIndex,
  SubtitleAutoLoad, subtitleOverlayEnabled, SubtitleCue,
} from '../player/avSettings';
import {loadAvPrefs, saveAvPrefs} from '../player/avSettingsStore';
import {clearProgress, loadProgress, saveProgress} from '../player/progressStore';
import {shouldWriteProgress} from '../player/progressWriteback';
import {normalizeStatePath, resolveSkipScope, skipScopeLabel} from '../player/skipScope';
import {decideResume, resolveStartAt} from '../player/resumeLogic';
import {planAutoSkip, resolveSeekTarget} from '../player/seekLogic';
import {clampTime, inIntro, inOutro, SkipConfig} from '../player/skipLogic';
import {
  clearSkipConfigForPath, loadSkipConfig, loadSkipConfigForPath,
  saveSkipConfig, saveSkipConfigForPath,
} from '../player/skipStore';
import {
  buildBasicAuth,
  buildWebdavUrl,
  resolveWebdavHost,
  resolveWebdavPort,
  WebDAVStatus,
} from '../player/videoSource';
import OnlineSubtitleSheet from './OnlineSubtitleSheet';
import CastSheet from './CastSheet';
import {CastNative} from '../native/CastNative';
import type {CastDevice} from '../player/castLogic';

function fmt(sec: number): string {
  const s = Math.max(0, Math.floor(sec || 0));
  return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
}

interface ResumeModalState {
  visible: boolean;
  saved: number;
  uri: string;
  headers: Record<string, string>;
}

export default function PlayerScreen({embedded = false, sourcePath = '',
  onFullscreenChange}: {
  embedded?: boolean; sourcePath?: string; onFullscreenChange?: (full: boolean) => void;
} = {}) {
  const navigation = useNavigation();
  const videoRef = useRef<any>(null);

  const osdTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const hudTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const holdTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const singleTapTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const lastTapAtRef = useRef(0);
  const lastProgressSaveRef = useRef(0);
  const pendingSeekRef = useRef<{target: number; at: number} | null>(null);
  const pendingStartRef = useRef(0);
  const lastAutoSkipRef = useRef<{target: number; at: number} | null>(null);
  const scrubbingRef = useRef(false);
  const stageWidthRef = useRef(360);
  const miniTrackWidthRef = useRef(300);

  const uriRef = useRef('');
  const timeRef = useRef(0);
  const durationRef = useRef(0);
  const playingRef = useRef(false);
  const lockedRef = useRef(false);
  const rotatedRef = useRef(false);
  const brightnessRef = useRef(1);
  const volumeRef = useRef(0.7);
  const rateRef = useRef(1);
  const holdActiveRef = useRef(false);
  const pipActiveRef = useRef(false);
  const fullscreenRef = useRef(false);
  const skipScopeRef = useRef<'file' | 'global' | 'default'>('global');
  const lastRemoteWriteRef = useRef(0);
  const prefsRef = useRef<PlayerPrefs>({...DEFAULT_PLAYER_PREFS});
  const avPrefsRef = useRef<AvPrefs>({...DEFAULT_AV_PREFS, eq: {...DEFAULT_AV_PREFS.eq}});
  const primaryCuesRef = useRef<SubtitleCue[]>([]);
  const secondaryCuesRef = useRef<SubtitleCue[]>([]);
  const cfgRef = useRef<SkipConfig>({introEnd: 0, outroStart: 0, autoSkip: true});
  const reloadOverlayRef = useRef<() => void>(() => {});

  const gestureRef = useRef({
    startX: 0,
    startY: 0,
    startPageX: 0,
    startPageY: 0,
    lastPageX: 0,
    lastPageY: 0,
    moved: false,
    axis: null as GestureAxis | null,
    holdActive: false,
    swipeSide: 'brightness' as SwipeSide,
    dragStartTime: 0,
    dragTime: 0,
  });
  const gestureHandlersRef = useRef<{
    onGrant?: (evt: any, gs: any) => void;
    onMove?: (evt: any, gs: any) => void;
    onRelease?: (evt: any, gs: any) => void;
    onTerminate?: (evt: any, gs: any) => void;
  }>({});

  const [uri, setUri] = useState('');
  const [sourceSeq, setSourceSeq] = useState(0);
  const [urlInput, setUrlInput] = useState('');
  const [headers, setHeaders] = useState<Record<string, string>>({});
  const [wdStatus, setWdStatus] = useState<WebDAVStatus | null>(null);
  const [wdHost, setWdHost] = useState('');
  const [wdPort, setWdPort] = useState('5246');

  const [time, setTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [cfg, setCfg] = useState<SkipConfig>({introEnd: 0, outroStart: 0, autoSkip: true});
  const [introText, setIntroText] = useState('');
  const [outroText, setOutroText] = useState('');
  const [osd, setOsd] = useState('');
  const [hud, setHud] = useState<{title: string; ratio: number} | null>(null);

  const [prefs, setPrefs] = useState<PlayerPrefs>({...DEFAULT_PLAYER_PREFS});
  const [jumpText, setJumpText] = useState(String(DEFAULT_PLAYER_PREFS.jumpSeconds));
  const [rate, setRate] = useState(1);
  const [holdActive, setHoldActive] = useState(false);
  const [volume, setVolume] = useState(0.7);
  const [brightness, setBrightness] = useState(1);
  const [timeMode, setTimeMode] = useState<TimeMode>('cur');
  const [controlsVisible, setControlsVisible] = useState(true);
  const [locked, setLocked] = useState(false);
  const [rotated, setRotated] = useState(false);
  const [pipActive, setPipActive] = useState(false);
  const [pipSupported, setPipSupported] = useState(true);
  const [fullscreen, setFullscreen] = useState(false);
  const [skipScope, setSkipScope] = useState<'file' | 'global' | 'default'>('global');
  const [speedModal, setSpeedModal] = useState(false);
  const [avPrefs, setAvPrefs] = useState<AvPrefs>({...DEFAULT_AV_PREFS, eq: {...DEFAULT_AV_PREFS.eq}});
  const [avModal, setAvModal] = useState(false);
  const [onlineSubVisible, setOnlineSubVisible] = useState(false);
  const [castModal, setCastModal] = useState(false);
  const [castDevice, setCastDevice] = useState<CastDevice | null>(null);

  useEffect(() => {
    CastNative.current().then(st => {
      if (st?.connected && st.device) setCastDevice(st.device);
    }).catch(() => {});
  }, []);
  const [avTab, setAvTab] = useState<'ratio' | 'audio' | 'sub' | 'more'>('sub');
  const [audioTracks, setAudioTracks] = useState<Array<{index: number; title?: string; language?: string}>>([]);
  const [embeddedTextTracks, setEmbeddedTextTracks] = useState<Array<{index: number; title?: string; language?: string}>>([]);
  const [externalSubs, setExternalSubs] = useState<MediaSubtitleTrack[]>([]);
  const [selectedAudioIndex, setSelectedAudioIndex] = useState<number | null>(null);
  const [selectedTextIndex, setSelectedTextIndex] = useState<number | null>(null);
  const [primaryCue, setPrimaryCue] = useState('');
  const [secondaryCue, setSecondaryCue] = useState('');
  const [resumeModal, setResumeModal] = useState<ResumeModalState>({
    visible: false,
    saved: 0,
    uri: '',
    headers: {},
  });

  const [dev, setDev] = useState<DeviceStatus | null>(null);
  const [clock, setClock] = useState(() => formatClock(new Date()));
  const [netSpeedBps, setNetSpeedBps] = useState(0);
  const [bandwidthBps, setBandwidthBps] = useState(0);

  // 最新值同步到 ref，供手势/PanResponder 与定时器读取
  uriRef.current = uri;
  timeRef.current = time;
  durationRef.current = duration;
  playingRef.current = playing;
  lockedRef.current = locked;
  rotatedRef.current = rotated;
  brightnessRef.current = brightness;
  volumeRef.current = volume;
  rateRef.current = rate;
  holdActiveRef.current = holdActive;
  pipActiveRef.current = pipActive;
  prefsRef.current = prefs;
  avPrefsRef.current = avPrefs;
  cfgRef.current = cfg;

  const showOsd = useCallback((msg: string) => {
    setOsd(msg);
    if (osdTimer.current) {
      clearTimeout(osdTimer.current);
    }
    osdTimer.current = setTimeout(() => setOsd(''), 1400);
  }, []);

  const showHud = useCallback((title: string, ratio: number) => {
    const safe = Number.isFinite(ratio) ? Math.min(1, Math.max(0, ratio)) : 0;
    setHud({title, ratio: safe});
    if (hudTimer.current) {
      clearTimeout(hudTimer.current);
    }
    hudTimer.current = setTimeout(() => setHud(null), 900);
  }, []);

  // 统一 seek 入口：clamp 到 [0,duration]、更新 pending 收敛窗口并屏蔽旧 onProgress 回跳
  const seekTo = useCallback(
    (target: number, label?: string): boolean => {
      if (!uriRef.current || durationRef.current <= 0) {
        return false;
      }
      const t = resolveSeekTarget(target, durationRef.current);
      pendingSeekRef.current = {target: t, at: Date.now()};
      timeRef.current = t;
      setTime(t);
      try {
        videoRef.current?.seek(t);
      } catch (e) {
        // 播放器未就绪时忽略，onLoad 后会按 pendingStart 补齐
      }
      if (label) {
        showOsd(label);
      }
      return true;
    },
    [showOsd],
  );

  const togglePlay = useCallback(() => {
    if (!uriRef.current) {
      return;
    }
    const next = !playingRef.current;
    playingRef.current = next;
    setPlaying(next);
    const currentRate = holdActiveRef.current
      ? clampHoldRate(prefsRef.current.holdRate)
      : rateRef.current;
    showOsd(next ? '播放 ' + formatRate(currentRate) : '暂停');
  }, [showOsd]);

  const writeRemoteProgress = useCallback((t: number, dur: number, force = false) => {
    const p = normalizeStatePath(sourcePath || uriRef.current);
    if (!p || p === '/') return;
    const now = Date.now();
    if (!force && !shouldWriteProgress(now, lastRemoteWriteRef.current, t, dur)) return;
    lastRemoteWriteRef.current = now;
    api.mediaSaveProgress(p, t, dur).catch(() => {});
  }, [sourcePath]);

  const startSource = useCallback(
    (nextUri: string, nextHeaders: Record<string, string>, startAt: number) => {
      const p = prefsRef.current;
      const initialRate = p.rememberRate ? clampRate(p.savedRate) : 1;
      uriRef.current = nextUri;
      timeRef.current = startAt;
      durationRef.current = 0;
      playingRef.current = true;
      pendingSeekRef.current = null;
      pendingStartRef.current = startAt;
      lastAutoSkipRef.current = null;
      lastProgressSaveRef.current = 0;
      scrubbingRef.current = false;
      holdActiveRef.current = false;
      rateRef.current = initialRate;
      pipActiveRef.current = false;
      setHoldActive(false);
      setRate(initialRate);
      setPipActive(false);
      setHeaders(nextHeaders);
      setUri(nextUri);
      setSourceSeq(s => s + 1);
      setTime(startAt);
      setDuration(0);
      setPlaying(true);
      setControlsVisible(true);
      showOsd('已载入片源' + (startAt > 0 ? ' · 续播 ' + fmt(startAt) : ''));
    },
    [showOsd],
  );

  const loadSource = useCallback(async (rawOverride?: string) => {
    const raw = (rawOverride !== undefined ? rawOverride : urlInput).trim();
    if (!raw) {
      showOsd('请输入 WebDAV 路径或完整视频地址');
      return;
    }
    const host = resolveWebdavHost(wdStatus, wdHost) || '127.0.0.1';
    const port = resolveWebdavPort(wdStatus, wdPort);
    const resolved = buildWebdavUrl(raw, host, port);
    let user = '';
    let pwd = '';
    try {
      const saved = api.getSessionCred();
      const cred = await api.webdavCred();
      user = (saved && saved.u) || cred.username || '';
      pwd = (saved && saved.p) || cred.token || '';
    } catch (e) {
      // 直链场景可能未登录, 不阻塞播放
    }
    const auth = buildBasicAuth(user, pwd);
    const nextHeaders: Record<string, string> = auth ? {Authorization: auth} : {};
    const savedTime = await loadProgress(resolved);
    const decision = decideResume(prefsRef.current.resumePolicy, savedTime);
    if (decision.action === 'ask') {
      setResumeModal({visible: true, saved: decision.time, uri: resolved, headers: nextHeaders});
      return;
    }
    if (decision.action === 'resume') {
      startSource(resolved, nextHeaders, decision.time);
    } else {
      if (decision.action === 'replay') {
        clearProgress(resolved).catch(() => {});
      }
      startSource(resolved, nextHeaders, 0);
    }
  }, [urlInput, wdStatus, wdHost, wdPort, showOsd, startSource]);

  const autoSourceRef = useRef('');
  useEffect(() => {
    const p = String(sourcePath || '').trim();
    if (!p) return;
    if (!wdStatus) {
      setUrlInput(p);
      return;
    }
    const key = p + '|ready';
    if (autoSourceRef.current === key) return;
    autoSourceRef.current = key;
    setUrlInput(p);
    loadSource(p);
  }, [sourcePath, wdStatus, loadSource]);

  const applyPrefs = useCallback((next: PlayerPrefs) => {
    const normalized = normalizePrefs(next);
    prefsRef.current = normalized;
    setPrefs(normalized);
    savePlayerPrefs(normalized).catch(() => {});
  }, []);

  const selectRate = useCallback(
    (v: number) => {
      const nextRate = clampRate(v);
      rateRef.current = nextRate;
      setRate(nextRate);
      applyPrefs({...prefsRef.current, savedRate: nextRate});
      showOsd('倍速 ' + formatRate(nextRate));
    },
    [applyPrefs, showOsd],
  );

  const toggleRememberRate = useCallback(() => {
    const p = prefsRef.current;
    const next = !p.rememberRate;
    applyPrefs({...p, rememberRate: next, savedRate: rateRef.current});
    showOsd(next ? '已记住倍速 ' + formatRate(rateRef.current) : '已取消记住倍速');
  }, [applyPrefs, showOsd]);

  const changeHoldRate = useCallback(
    (delta: number) => {
      const next = clampHoldRate(prefsRef.current.holdRate + delta);
      applyPrefs({...prefsRef.current, holdRate: next});
      showOsd('长按临时倍速 ' + formatRate(next));
    },
    [applyPrefs, showOsd],
  );

  const commitJumpText = useCallback(
    (txt: string) => {
      const v = parseInt(txt, 10);
      const next = Number.isFinite(v) ? clampJumpSeconds(v) : prefsRef.current.jumpSeconds;
      setJumpText(String(next));
      applyPrefs({...prefsRef.current, jumpSeconds: next});
    },
    [applyPrefs],
  );

  const setResumePolicy = useCallback(
    (policy: ResumePolicy) => {
      applyPrefs({...prefsRef.current, resumePolicy: policy});
      showOsd('续播策略：' + (policy === 'ask' ? '询问' : policy === 'resume' ? '直接续播' : '从头播放'));
    },
    [applyPrefs, showOsd],
  );

  const toggleAutoPip = useCallback(() => {
    const next = !prefsRef.current.autoPip;
    applyPrefs({...prefsRef.current, autoPip: next});
    showOsd(next ? '退后台自动 PiP 已开启' : '退后台自动 PiP 已关闭');
  }, [applyPrefs, showOsd]);

  const toggleLock = useCallback(() => {
    const next = !lockedRef.current;
    lockedRef.current = next;
    setLocked(next);
    if (next) {
      if (holdTimer.current) {
        clearTimeout(holdTimer.current);
        holdTimer.current = null;
      }
      if (singleTapTimer.current) {
        clearTimeout(singleTapTimer.current);
        singleTapTimer.current = null;
      }
      const g = gestureRef.current;
      if (g.holdActive) {
        g.holdActive = false;
        holdActiveRef.current = false;
        setHoldActive(false);
      }
      scrubbingRef.current = false;
      setControlsVisible(false);
      showOsd('手势已锁定');
    } else {
      setControlsVisible(true);
      showOsd('手势已解锁');
    }
  }, [showOsd]);

  const unlockGestures = useCallback(() => {
    lockedRef.current = false;
    setLocked(false);
    setControlsVisible(true);
    showOsd('手势已解锁');
  }, [showOsd]);

  const toggleOrientation = useCallback(() => {
    const next = !rotatedRef.current;
    rotatedRef.current = next;
    setRotated(next);
    PlayerNative.setOrientation(next ? 'landscape' : 'portrait')
      .then(ok => {
        if (!ok) {
          showOsd('当前设备不支持方向切换');
        }
      })
      .catch(() => showOsd('方向切换失败'));
    showOsd(next ? '横屏' : '竖屏');
  }, [showOsd]);

  const toggleFullscreen = useCallback(() => {
    const next = !fullscreenRef.current;
    fullscreenRef.current = next;
    setFullscreen(next);
    onFullscreenChange?.(next);
    PlayerNative.setOrientation(next ? 'landscape' : 'portrait').catch(() => {});
    showOsd(next ? '全屏 · 底栏已隐藏' : '退出全屏');
  }, [onFullscreenChange, showOsd]);

  const togglePip = useCallback(() => {
    if (!uriRef.current) {
      showOsd('请先载入片源');
      return;
    }
    if (!pipSupported) {
      showOsd('当前设备不支持画中画');
      return;
    }
    if (pipActiveRef.current) {
      try {
        videoRef.current?.exitPictureInPicture?.();
      } catch (e) {
        // ignore
      }
      pipActiveRef.current = false;
      setPipActive(false);
      showOsd('退出画中画');
    } else {
      try {
        videoRef.current?.enterPictureInPicture?.();
      } catch (e) {
        // ignore
      }
      showOsd('进入画中画');
    }
  }, [pipSupported, showOsd]);

  // P3 单片 F06：按 /dav 路径优先持久化，全局默认仅作兜底
  const applyCfg = useCallback((next: SkipConfig) => {
    cfgRef.current = next;
    setCfg(next);
    const p = normalizeStatePath(sourcePath);
    if (p && p !== '/') {
      saveSkipConfigForPath(p, next);
      api.mediaSaveSkip(p, {
        intro_end: next.introEnd, outro_start: next.outroStart, auto_skip: next.autoSkip,
      }).catch(() => {});
      skipScopeRef.current = 'file';
      setSkipScope('file');
    } else {
      saveSkipConfig(next);
      skipScopeRef.current = 'global';
      setSkipScope('global');
    }
  }, [sourcePath]);

  const clearFileSkip = useCallback(() => {
    const p = normalizeStatePath(sourcePath);
    if (p && p !== '/') {
      clearSkipConfigForPath(p);
      api.mediaSaveSkip(p, {clear: true}).catch(() => {});
    }
    loadSkipConfig().then(c => {
      cfgRef.current = c;
      setCfg(c);
      setIntroText(c.introEnd > 0 ? String(Math.round(c.introEnd)) : '');
      setOutroText(c.outroStart > 0 ? String(Math.round(c.outroStart)) : '');
      const sc = c.introEnd > 0 || c.outroStart > 0 ? 'global' : 'default';
      skipScopeRef.current = sc;
      setSkipScope(sc);
    });
    showOsd('已恢复全局片头片尾配置');
  }, [sourcePath, showOsd]);

  const commitIntroText = (txt: string) => {
    setIntroText(txt);
    const v = parseInt(txt, 10);
    const safeDur = durationRef.current > 0 ? durationRef.current : 180;
    const introEnd = isFinite(v) ? clampTime(v, safeDur - 1) : 0;
    applyCfg({...cfgRef.current, introEnd});
    if (introEnd > 0) {
      showOsd('片头标记 ' + fmt(introEnd));
    }
  };

  const commitOutroText = (txt: string) => {
    setOutroText(txt);
    const v = parseInt(txt, 10);
    const safeDur = durationRef.current > 0 ? durationRef.current : 180;
    const outroStart = isFinite(v) ? clampTime(v, safeDur) : 0;
    applyCfg({...cfgRef.current, outroStart});
    if (outroStart > 0) {
      showOsd('片尾标记 ' + fmt(outroStart));
    }
  };

  const useCurrentAsIntro = () => {
    const t = timeRef.current;
    const safeDur = durationRef.current > 0 ? durationRef.current : 180;
    const introEnd = clampTime(t, safeDur - 1);
    applyCfg({...cfgRef.current, introEnd});
    setIntroText(String(Math.round(introEnd)));
    showOsd('以当前时间设为片头结束 ' + fmt(introEnd));
  };

  const useCurrentAsOutro = () => {
    const t = timeRef.current;
    const safeDur = durationRef.current > 0 ? durationRef.current : 180;
    const outroStart = clampTime(t, safeDur);
    applyCfg({...cfgRef.current, outroStart});
    setOutroText(String(Math.round(outroStart)));
    showOsd('以当前时间设为片尾开始 ' + fmt(outroStart));
  };

  const doSkipIntro = () => {
    if (cfg.introEnd > 0) {
      seekTo(cfg.introEnd, '已跳过片头');
    }
  };

  const doSkipOutro = () => {
    if (durationRef.current > 0) {
      seekTo(durationRef.current, '已跳过片尾');
    }
  };

  const seekByPress = (evt: any) => {
    const x = evt?.nativeEvent?.locationX;
    if (typeof x !== 'number' || durationRef.current <= 0) {
      return;
    }
    const t = clampTime((x / 300) * durationRef.current, durationRef.current);
    seekTo(t, '跳转 ' + fmt(t));
  };

  const seekByMiniPress = (evt: any) => {
    const x = evt?.nativeEvent?.locationX;
    const w = miniTrackWidthRef.current;
    if (typeof x !== 'number' || w <= 0 || durationRef.current <= 0) {
      return;
    }
    const t = clampTime((x / w) * durationRef.current, durationRef.current);
    seekTo(t, '跳转 ' + fmt(t));
  };

  const handleTap = useCallback(
    (x: number) => {
      if (!uriRef.current) {
        loadSource();
        return;
      }
      const now = Date.now();
      if (isDoubleTap(lastTapAtRef.current, now)) {
        lastTapAtRef.current = 0;
        if (singleTapTimer.current) {
          clearTimeout(singleTapTimer.current);
          singleTapTimer.current = null;
        }
        const zone = classifyTapZone(x, stageWidthRef.current);
        const action = doubleTapAction(
          zone,
          timeRef.current,
          durationRef.current,
          prefsRef.current.jumpSeconds,
        );
        if (action.type === 'togglePlay') {
          togglePlay();
        } else {
          seekTo(action.target, action.label + ' ' + fmt(action.target));
        }
        return;
      }
      lastTapAtRef.current = now;
      if (singleTapTimer.current) {
        clearTimeout(singleTapTimer.current);
      }
      singleTapTimer.current = setTimeout(() => {
        singleTapTimer.current = null;
        setControlsVisible(v => !v);
      }, DOUBLE_TAP_MS);
    },
    [loadSource, seekTo, togglePlay],
  );

  // F02/F03/F04/F05 手势响应
  const onGrant = (evt: any) => {
    if (lockedRef.current) {
      return;
    }
    const ne = evt?.nativeEvent || {};
    const pageX = Number.isFinite(ne.pageX) ? ne.pageX : 0;
    const pageY = Number.isFinite(ne.pageY) ? ne.pageY : 0;
    const locX = Number.isFinite(ne.locationX) ? ne.locationX : 0;
    const locY = Number.isFinite(ne.locationY) ? ne.locationY : 0;
    const g = gestureRef.current;
    g.startX = locX;
    g.startY = locY;
    g.startPageX = pageX;
    g.startPageY = pageY;
    g.lastPageX = pageX;
    g.lastPageY = pageY;
    g.moved = false;
    g.axis = null;
    g.holdActive = false;
    g.swipeSide = swipeSideFor(locX, stageWidthRef.current);
    g.dragStartTime = timeRef.current;
    g.dragTime = timeRef.current;
    if (holdTimer.current) {
      clearTimeout(holdTimer.current);
      holdTimer.current = null;
    }
    if (uriRef.current) {
      holdTimer.current = setTimeout(() => {
        holdTimer.current = null;
        const gg = gestureRef.current;
        if (gg.moved || lockedRef.current || !uriRef.current) {
          return;
        }
        gg.holdActive = true;
        holdActiveRef.current = true;
        setHoldActive(true);
        showOsd('长按临时 ' + formatRate(clampHoldRate(prefsRef.current.holdRate)));
      }, LONG_PRESS_MS);
    }
  };

  const onMove = (evt: any) => {
    if (lockedRef.current) {
      return;
    }
    const g = gestureRef.current;
    if (g.holdActive) {
      return;
    }
    const ne = evt?.nativeEvent || {};
    const pageX = Number.isFinite(ne.pageX) ? ne.pageX : g.lastPageX;
    const pageY = Number.isFinite(ne.pageY) ? ne.pageY : g.lastPageY;
    const dxTotal = pageX - g.startPageX;
    const dyTotal = pageY - g.startPageY;
    if (!g.moved) {
      const axis = classifyAxis(dxTotal, dyTotal, MOVE_THRESHOLD);
      if (!axis) {
        return;
      }
      g.moved = true;
      g.axis = axis;
      if (holdTimer.current) {
        clearTimeout(holdTimer.current);
        holdTimer.current = null;
      }
      if (axis === 'horizontal') {
        scrubbingRef.current = true;
      }
    }
    if (!uriRef.current) {
      g.lastPageX = pageX;
      g.lastPageY = pageY;
      return;
    }
    if (g.axis === 'vertical') {
      const dyStep = pageY - g.lastPageY;
      if (g.swipeSide === 'brightness') {
        const next = applyBrightnessDelta(brightnessRef.current, dyStep);
        brightnessRef.current = next;
        setBrightness(next);
        PlayerNative.setBrightness(next).catch(() => {});
        showHud('亮度 ' + Math.round(next * 100) + '%', next);
      } else {
        const next = applyVolumeDelta(volumeRef.current, dyStep);
        volumeRef.current = next;
        setVolume(next);
        showHud('音量 ' + Math.round(next * 100) + '%', next);
      }
    } else if (g.axis === 'horizontal') {
      const width = stageWidthRef.current > 0 ? stageWidthRef.current : 360;
      const dur = durationRef.current;
      if (dur > 0) {
        const next = clampTime(g.dragStartTime + (dxTotal / width) * dur, dur);
        g.dragTime = next;
        timeRef.current = next;
        setTime(next);
      }
    }
    g.lastPageX = pageX;
    g.lastPageY = pageY;
  };

  const onRelease = (evt: any) => {
    if (holdTimer.current) {
      clearTimeout(holdTimer.current);
      holdTimer.current = null;
    }
    const g = gestureRef.current;
    if (lockedRef.current) {
      return;
    }
    if (g.holdActive) {
      g.holdActive = false;
      holdActiveRef.current = false;
      setHoldActive(false);
      showOsd('松开恢复 ' + formatRate(rateRef.current));
      return;
    }
    if (g.moved) {
      if (g.axis === 'horizontal') {
        scrubbingRef.current = false;
        const dur = durationRef.current;
        if (dur > 0 && uriRef.current) {
          const t = clampTime(g.dragTime, dur);
          seekTo(t, '跳转 ' + fmt(t));
        }
      }
      return;
    }
    const ne = evt?.nativeEvent || {};
    const x = Number.isFinite(ne.locationX) ? ne.locationX : g.startX;
    handleTap(x);
  };

  const onTerminate = () => {
    if (holdTimer.current) {
      clearTimeout(holdTimer.current);
      holdTimer.current = null;
    }
    const g = gestureRef.current;
    if (g.holdActive) {
      g.holdActive = false;
      holdActiveRef.current = false;
      setHoldActive(false);
    }
    if (g.moved && g.axis === 'horizontal') {
      scrubbingRef.current = false;
      const dur = durationRef.current;
      if (dur > 0 && uriRef.current) {
        const t = clampTime(g.dragTime, dur);
        seekTo(t, '跳转 ' + fmt(t));
      }
    }
  };

  gestureHandlersRef.current = {onGrant, onMove, onRelease, onTerminate};

  const panResponder = useRef(
    PanResponder.create({
      onStartShouldSetPanResponder: () => true,
      onMoveShouldSetPanResponder: () => true,
      onPanResponderTerminationRequest: () => false,
      onPanResponderGrant: (evt, gs) => gestureHandlersRef.current.onGrant?.(evt, gs),
      onPanResponderMove: (evt, gs) => gestureHandlersRef.current.onMove?.(evt, gs),
      onPanResponderRelease: (evt, gs) => gestureHandlersRef.current.onRelease?.(evt, gs),
      onPanResponderTerminate: (evt, gs) => gestureHandlersRef.current.onTerminate?.(evt, gs),
    }),
  ).current;

  // F10/F13/F14/F15 音轨与字幕
  const applyAvPrefs = useCallback((next: AvPrefs) => {
    const normalized = normalizeAvPrefs(next);
    avPrefsRef.current = normalized;
    setAvPrefs(normalized);
    saveAvPrefs(normalized).catch(() => {});
  }, []);

  const openAv = useCallback((tab: 'ratio' | 'audio' | 'sub' | 'more') => {
    setAvTab(tab);
    setAvModal(true);
  }, []);

  const loadOverlayCues = useCallback(async (
    rows: MediaSubtitleTrack[], sub: MediaSubtitleTrack | null,
  ) => {
    primaryCuesRef.current = [];
    secondaryCuesRef.current = [];
    setPrimaryCue('');
    setSecondaryCue('');
    if (!sub || !rows.length) return;
    const host = resolveWebdavHost(wdStatus, wdHost) || '127.0.0.1';
    const port = resolveWebdavPort(wdStatus, wdPort);
    const picks = [sub];
    if (avPrefsRef.current.secondarySubtitle) {
      const alt = rows.find(r => r.path !== sub.path);
      if (alt) picks.push(alt);
    }
    const texts = await Promise.all(picks.map(async tr => {
      const u = buildWebdavUrl(tr.path || tr.url, host, port);
      try {
        // tr.url 已带 /dav 前缀(后端 dav_url)，buildWebdavUrl 会再拼一次 /dav，
        // 所以这里必须传不带前缀的 tr.path，避免 /dav/dav/... 404。
        const res = await fetch(u, {headers});
        if (!res.ok) return '';
        return await res.text();
      } catch {
        return '';
      }
    }));
    primaryCuesRef.current = parseSubtitleCues(texts[0] || '');
    secondaryCuesRef.current = texts.length > 1 ? parseSubtitleCues(texts[1] || '') : [];
    setPrimaryCue(cueAtTime(primaryCuesRef.current, timeRef.current));
    setSecondaryCue(cueAtTime(secondaryCuesRef.current, timeRef.current));
  }, [wdStatus, wdHost, wdPort, headers]);

  const refreshExternalSubtitles = useCallback((autoMode: SubtitleAutoLoad) => {
    const p = normalizeStatePath(sourcePath || uriRef.current);
    if (!p || p === '/' || autoMode === 'off') {
      setExternalSubs([]);
      primaryCuesRef.current = [];
      secondaryCuesRef.current = [];
      setPrimaryCue('');
      setSecondaryCue('');
      return;
    }
    api.mediaSubtitles(p, autoMode)
      .then(d => {
        const rows = Array.isArray(d?.items) ? d.items : [];
        setExternalSubs(rows);
        setSelectedTextIndex(prev => (rows.length ? (prev === null ? 0 : prev) : null));
        if (rows.length && subtitleOverlayEnabled(avPrefsRef.current)) {
          loadOverlayCues(rows, rows[0]);
        }
      })
      .catch(() => {
        setExternalSubs([]);
      });
  }, [sourcePath, loadOverlayCues]);

  // source.textTracks 的 uri 需要完整地址(ExoPlayer 侧加载外挂字幕)，
  // 后端返回的 url 只是 /dav 相对路径，这里统一补成 http://host:port/dav/...
  const allTextTracks = buildTextTracks(externalSubs.map(s => ({
    ...s,
    url: buildWebdavUrl(
      s.path || s.url,
      resolveWebdavHost(wdStatus, wdHost) || '127.0.0.1',
      resolveWebdavPort(wdStatus, wdPort),
    ),
  })));
  // avPrefs 异步恢复晚于 onLoad 时(重启后副字幕/彩色设置已开但未加载叠层)，恢复后再补一次
  reloadOverlayRef.current = () => {
    if (!externalSubs.length || !subtitleOverlayEnabled(avPrefsRef.current)) return;
    const sub = pickOverlaySub(selectedTextIndex, embeddedTextTracks, externalSubs) || externalSubs[0];
    loadOverlayCues(externalSubs, sub);
  };
  const textTrackOptions = embeddedTextTracks.length > 0
    ? embeddedTextTracks.map((t, i) => ({
        index: typeof t.index === 'number' ? t.index : i,
        title: t.title || '轨道 ' + (i + 1),
        language: t.language || '',
      }))
    : externalSubs.map((s, i) => ({index: i, title: s.title, language: s.language}));
  const overlayOn = subtitleOverlayEnabled(avPrefs);
  const selectedAudioTrack = selectTrackByIndex(selectedAudioIndex) as any;
  const nativeTextIdx = resolveNativeTextIndex(
    selectedTextIndex, embeddedTextTracks as Array<{index: number}>, externalSubs.length,
  );
  const selectedTextTrack = overlayOn
    ? {type: 'disabled' as any}
    : selectTrackByIndex(nativeTextIdx) as any;
  const videoSubtitleStyle = {
    fontSize: avPrefs.subtitleSize,
    paddingBottom: avPrefs.subtitleBottom,
    opacity: avPrefs.subtitleOpacity,
  };

  const selectTextTrack = useCallback((i: number) => {
    setSelectedTextIndex(i);
    const label = textTrackOptions[i]?.title || '轨道 ' + (i + 1);
    showOsd('主字幕 · ' + label);
    if (subtitleOverlayEnabled(avPrefsRef.current)) {
      const sub = pickOverlaySub(i, embeddedTextTracks, externalSubs);
      loadOverlayCues(externalSubs, sub);
    }
  }, [textTrackOptions, embeddedTextTracks, externalSubs, loadOverlayCues, showOsd]);

  const onAudioTracks = useCallback((e: any) => {
    const list = Array.isArray(e?.audioTracks) ? e.audioTracks : [];
    setAudioTracks(list);
    if (list.length > 0) {
      setSelectedAudioIndex(prev => {
        if (prev !== null && prev < list.length) return prev;
        const def = list.findIndex((t: any) => t.selected);
        return def >= 0 ? def : 0;
      });
    }
  }, []);

  const onTextTracks = useCallback((e: any) => {
    const list = Array.isArray(e?.textTracks) ? e.textTracks : [];
    setEmbeddedTextTracks(list);
    if (list.length > 0) {
      setSelectedTextIndex(prev => {
        if (prev !== null && prev < list.length) return prev;
        const def = list.findIndex((t: any) => t.selected);
        return def >= 0 ? def : 0;
      });
    }
  }, []);

  // 视频事件
  const onLoad = (e: any) => {
    const dur = Number(e?.duration) || 0;
    if (Array.isArray(e?.audioTracks)) setAudioTracks(e.audioTracks);
    if (Array.isArray(e?.textTracks)) setEmbeddedTextTracks(e.textTracks);
    refreshExternalSubtitles(avPrefsRef.current.subtitleAutoLoad);
    durationRef.current = dur;
    setDuration(dur);
    const pendingStart = pendingStartRef.current;
    pendingStartRef.current = 0;
    if (pendingStart > 0) {
      const start = resolveStartAt(pendingStart, dur);
      if (start > 0 && dur > 0) {
        seekTo(start);
      } else {
        timeRef.current = 0;
        setTime(0);
      }
    }
  };

  const onProgress = (e: any) => {
    const t = Number(e?.currentTime);
    if (!Number.isFinite(t)) {
      return;
    }
    if (scrubbingRef.current) {
      return;
    }
    const pending = pendingSeekRef.current;
    if (pending) {
      if (!shouldAcceptProgress(t, pending.target, pending.at, Date.now())) {
        return;
      }
      pendingSeekRef.current = null;
    }
    timeRef.current = t;
    setTime(t);
    if (subtitleOverlayEnabled(avPrefsRef.current)) {
      setPrimaryCue(cueAtTime(primaryCuesRef.current, t));
      setSecondaryCue(cueAtTime(secondaryCuesRef.current, t));
    }
    const u = uriRef.current;
    const dur = durationRef.current;
    const nearEnd = dur > 0 && t >= dur - 5;
    if (u && !nearEnd && Date.now() - lastProgressSaveRef.current >= 2000 && t >= 1) {
      lastProgressSaveRef.current = Date.now();
      saveProgress(u, t).catch(() => {});
      writeRemoteProgress(t, dur);
    }
  };

  const onEnd = () => {
    playingRef.current = false;
    setPlaying(false);
    pendingSeekRef.current = null;
    timeRef.current = 0;
    if (uriRef.current) {
      clearProgress(uriRef.current).catch(() => {});
      writeRemoteProgress(0, 0, true);
    }
  };

  const onBandwidthUpdate = (e: any) => {
    const b = Number(e?.bitrate);
    if (Number.isFinite(b) && b > 0) {
      setBandwidthBps(b);
    }
  };

  const onPipStatus = (e: any) => {
    const active = Boolean(e && e.isActive);
    pipActiveRef.current = active;
    setPipActive(active);
  };

  // 挂载: 载入 F06 配置 / 播放器偏好 / WebDAV 状态 / 系统亮度；卸载: 清理定时器与原生状态
  useEffect(() => {
    let mounted = true;
    loadPlayerPrefs().then(p => {
      if (!mounted) {
        return;
      }
      prefsRef.current = p;
      setPrefs(p);
      const initialRate = p.rememberRate ? clampRate(p.savedRate) : 1;
      rateRef.current = initialRate;
      setRate(initialRate);
    });
    loadAvPrefs().then(av => {
      if (!mounted) {
        return;
      }
      avPrefsRef.current = av;
      setAvPrefs(av);
      reloadOverlayRef.current();
    });
    api.webdavStatus()
      .then((d: any) => {
        if (mounted) {
          setWdStatus(d || null);
        }
      })
      .catch(() => {});
    PlayerNative.getBrightness()
      .then(v => {
        if (mounted && Number.isFinite(v) && v >= 0) {
          const b = Math.max(0.15, Math.min(1, v));
          brightnessRef.current = b;
          setBrightness(b);
        }
      })
      .catch(() => {});
    PlayerNative.isPipSupported()
      .then(v => {
        if (mounted) {
          setPipSupported(Boolean(v));
        }
      })
      .catch(() => {});
    return () => {
      mounted = false;
      if (osdTimer.current) {
        clearTimeout(osdTimer.current);
      }
      if (hudTimer.current) {
        clearTimeout(hudTimer.current);
      }
      if (holdTimer.current) {
        clearTimeout(holdTimer.current);
      }
      if (singleTapTimer.current) {
        clearTimeout(singleTapTimer.current);
      }
      const dur = durationRef.current;
      const nearEnd = dur > 0 && timeRef.current >= dur - 5;
      if (uriRef.current && timeRef.current > 0 && !nearEnd) {
        saveProgress(uriRef.current, timeRef.current).catch(() => {});
      }
      writeRemoteProgress(timeRef.current, durationRef.current, true);
      PlayerNative.setOrientation('auto').catch(() => {});
      PlayerNative.resetBrightness().catch(() => {});
    };
  }, []);

  // P3 单片 F06：切换片源时按路径加载本片跳过配置
  useEffect(() => {
    let alive = true;
    Promise.all([loadSkipConfig(), loadSkipConfigForPath(sourcePath)]).then(([g, f]) => {
      if (!alive) return;
      const resolved = resolveSkipScope(f, g);
      cfgRef.current = resolved.config;
      setCfg(resolved.config);
      skipScopeRef.current = resolved.scope;
      setSkipScope(resolved.scope);
      setIntroText(resolved.config.introEnd > 0 ? String(Math.round(resolved.config.introEnd)) : '');
      setOutroText(resolved.config.outroStart > 0 ? String(Math.round(resolved.config.outroStart)) : '');
    });
    return () => { alive = false; };
  }, [sourcePath]);

  // F06 自动跳过片头片尾（统一走 seekTo + 冷却去重）
  useEffect(() => {
    if (!uri || duration <= 0 || scrubbingRef.current) {
      return;
    }
    const plan = planAutoSkip(time, cfg, duration, lastAutoSkipRef.current, Date.now());
    if (plan) {
      lastAutoSkipRef.current = {target: plan.target, at: Date.now()};
      seekTo(plan.target, plan.label);
    }
  }, [time, cfg, duration, uri, seekTo]);

  // 偏好变化同步间隔输入框
  useEffect(() => {
    setJumpText(String(prefs.jumpSeconds));
  }, [prefs.jumpSeconds]);

  // F09 信息条: 时钟 + Wi-Fi/电量/流量采样
  useEffect(() => {
    let alive = true;
    let prevBytes: number | null = null;
    let prevAt = 0;
    const tick = async () => {
      if (!alive) {
        return;
      }
      setClock(formatClock(new Date()));
      try {
        const s = await PlayerNative.getDeviceStatus();
        if (!alive) {
          return;
        }
        setDev(s);
        if (s) {
          const now = Date.now();
          if (prevBytes != null && prevAt > 0) {
            setNetSpeedBps(computeRxBytesPerSec(prevBytes, s.rxBytes, now - prevAt));
          }
          prevBytes = s.rxBytes;
          prevAt = now;
        }
      } catch (e) {
        // 原生状态不可用时保留时钟与兜底文案
      }
    };
    tick();
    const id = setInterval(tick, 1000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, []);

  // 退后台回写进度
  useEffect(() => {
    const sub = AppState.addEventListener('change', state => {
      if (state === 'background' || state === 'inactive') {
        if (uriRef.current && timeRef.current > 0) {
          saveProgress(uriRef.current, timeRef.current).catch(() => {});
          writeRemoteProgress(timeRef.current, durationRef.current, true);
        }
        if (
          state === 'background' &&
          prefsRef.current.autoPip &&
          uriRef.current &&
          !pipActiveRef.current
        ) {
          try {
            videoRef.current?.enterPictureInPicture?.();
          } catch (e) {
            // 原生 PiP 不可用时忽略
          }
        }
      }
    });
    return () => sub.remove();
  }, [writeRemoteProgress]);

  // 续播弹窗操作
  const closeResumeModal = () => {
    setResumeModal(m => ({...m, visible: false}));
  };

  const resumeFromModal = () => {
    const m = resumeModal;
    setResumeModal(prev => ({...prev, visible: false}));
    if (m.uri) {
      startSource(m.uri, m.headers, m.saved);
    }
  };

  const replayFromModal = () => {
    const m = resumeModal;
    setResumeModal(prev => ({...prev, visible: false}));
    if (m.uri) {
      clearProgress(m.uri).catch(() => {});
      startSource(m.uri, m.headers, 0);
    }
  };

  const showSkipIntro = inIntro(time, cfg);
  const showSkipOutro = inOutro(time, cfg, duration);
  const safeDur = duration > 0 ? duration : 1;
  const pct = clampTime(time / safeDur, 1);
  const remaining = Math.max(0, duration - time);
  const leftLabel = timeMode === 'cur' ? fmt(time) : '-' + fmt(remaining);
  const rightLabel = timeMode === 'cur' ? '-' + fmt(remaining) : fmt(duration);
  const ctrlTimeText =
    timeMode === 'cur' ? fmt(time) + ' / ' + fmt(duration) : '-' + fmt(remaining);
  const normalRate = clampRate(rate);
  const playbackRate = holdActive ? clampHoldRate(prefs.holdRate) : normalRate;
  const speedBytes = netSpeedBps > 0 ? netSpeedBps : bandwidthBps > 0 ? bandwidthBps / 8 : 0;
  const speedText = uri !== '' && playing ? formatSpeed(speedBytes) : '0 KB/s';
  const wifiText = wifiLabel(dev);
  const batteryText = batteryLabel(dev);

  return (
    <View style={[st.root, embedded ? {paddingBottom: fullscreen ? 0 : 96} : null,
      fullscreen ? StyleSheet.absoluteFillObject : null]}>
      {/* 顶栏 + F05 锁定/方向；嵌入态隐藏返回键，由底栏切换 */}
      <View style={[st.topBar, embedded ? {paddingTop: 10} : null]}>
        {!embedded ? (
          <Pressable style={st.backBtn} onPress={() => (navigation as any).goBack?.()}>
            <Text style={st.backTxt}>‹ 返回</Text>
          </Pressable>
        ) : (
          <View style={st.backBtn} />
        )}
        <Text numberOfLines={1} style={st.title}>自研播放器 · ExoPlayer</Text>
        <View style={st.topActions}>
          <Pressable
            style={[st.iconBtn, locked ? st.iconBtnActive : null]}
            onPress={toggleLock}
            accessibilityLabel="手势锁定">
            <Text style={[st.iconTxt, locked ? st.iconTxtActive : null]}>锁</Text>
          </Pressable>
          <Pressable
            style={[st.iconBtn, rotated ? st.iconBtnActive : null]}
            onPress={toggleOrientation}
            accessibilityLabel="屏幕方向">
            <Text style={[st.iconTxt, rotated ? st.iconTxtActive : null]}>↻</Text>
          </Pressable>
          <Pressable
            style={[st.iconBtn, fullscreen ? st.iconBtnActive : null]}
            onPress={toggleFullscreen}
            accessibilityLabel="全屏切换">
            <Text style={[st.iconTxt, fullscreen ? st.iconTxtActive : null]}>⛶</Text>
          </Pressable>
        </View>
      </View>

      {/* F09 顶栏信息条 */}
      <View style={st.infoBar}>
        <Text style={st.infoItem} numberOfLines={1}>
          Wi-Fi <Text style={st.infoVal}>{wifiText}</Text>
        </Text>
        <Text style={st.infoItem} numberOfLines={1}>
          网速 <Text style={st.infoVal}>{speedText}</Text>
        </Text>
        <Text style={st.infoItem} numberOfLines={1}>
          时钟 <Text style={st.infoVal}>{clock}</Text>
        </Text>
        <Text style={st.infoItem} numberOfLines={1}>
          电量 <Text style={st.infoVal}>{batteryText}</Text>
        </Text>
      </View>

      {!!castDevice && (
        <View style={st.castBadge} pointerEvents="none">
          <Text style={st.castBadgeTxt} numberOfLines={1}>
            ▣ 已连接 · {castDevice.name}（骨架）
          </Text>
        </View>
      )}

      {/* 视频画面区(200px 基线) + 手势层 */}
      <View
        style={st.stage}
        onLayout={e => {
          stageWidthRef.current = e.nativeEvent.layout.width;
        }}>
        {uri !== '' && (
          <Video
            key={uri + '#' + sourceSeq}
            ref={videoRef}
            source={{uri, headers, textTracks: allTextTracks}}
            style={StyleSheet.absoluteFill}
            paused={!playing}
            rate={playbackRate}
            volume={volume}
            resizeMode={ratioToResizeMode(avPrefs.aspectRatio)}
            selectedAudioTrack={selectedAudioTrack}
            selectedTextTrack={selectedTextTrack}
            subtitleStyle={videoSubtitleStyle}
            progressUpdateInterval={250}
            reportBandwidth
            enterPictureInPictureOnLeave={prefs.autoPip && uri !== ''}
            onLoad={onLoad}
            onProgress={onProgress}
            onAudioTracks={onAudioTracks}
            onTextTracks={onTextTracks}
            onEnd={onEnd}
            onSeek={(e: any) => {
              const p = pendingSeekRef.current;
              const seekTime = Number(e?.seekTime);
              if (p && Number.isFinite(seekTime) && Math.abs(seekTime - p.target) < 0.5) {
                pendingSeekRef.current = null;
              }
            }}
            onBandwidthUpdate={onBandwidthUpdate}
            onPictureInPictureStatusChanged={onPipStatus}
            onError={(e: any) => {
              const failure = classifyPlaybackError(e);
              showOsd(failure.message + (failure.retryable ? ' · 可重试' : ''));
            }}
          />
        )}
        {uri === '' && (
          <View style={st.stagePlaceholder} pointerEvents="none">
            <Text style={st.stageTime}>未载入片源</Text>
            <Text style={st.stageHint}>在下方填写 WebDAV 路径或完整地址，点按载入</Text>
          </View>
        )}

        {/* 亮度遮罩 */}
        <View
          pointerEvents="none"
          style={[
            StyleSheet.absoluteFill,
            {backgroundColor: '#000', opacity: Math.max(0, 1 - brightness) * 0.25},
          ]}
        />

        {/* 手势捕获层(位于控制栏/锁定遮罩之下) */}
        <View
          style={StyleSheet.absoluteFill}
          pointerEvents={locked ? 'none' : 'auto'}
          {...panResponder.panHandlers}
        />

        {/* 暂停中央播放指示 */}
        {uri !== '' && !playing && (
          <View pointerEvents="none" style={st.centerWrap}>
            <View style={st.centerPlay}>
              <Text style={st.centerPlayTxt}>▶</Text>
            </View>
          </View>
        )}

        {/* F04 HUD */}
        {hud && (
          <View pointerEvents="none" style={st.hudWrap}>
            <View style={st.hud}>
              <Text style={st.hudTitle}>{hud.title}</Text>
              <View style={st.hudTrack}>
                <View
                  style={[
                    st.hudFill,
                    {width: `${Math.round(hud.ratio * 100)}%` as DimensionValue},
                  ]}
                />
              </View>
            </View>
          </View>
        )}

        {/* OSD */}
        {osd !== '' && (
          <View pointerEvents="none" style={st.osdWrap}>
            <View style={st.osd}>
              <Text style={st.osdTxt}>{osd}</Text>
            </View>
          </View>
        )}

        {/* F15 自绘字幕层(彩色/副字幕开启时接管, 关闭时由内核原生渲染) */}
        {overlayOn && (primaryCue !== '' || secondaryCue !== '') && (
          <View
            pointerEvents="none"
            style={[
              st.avSubWrap,
              {
                bottom: avPrefs.subtitleBottom,
                opacity: avPrefs.subtitleOpacity,
              },
            ]}>
            {primaryCue !== '' && (
              <Text
                style={[st.avSubMain, {
                  color: avPrefs.subtitleColor,
                  fontSize: avPrefs.subtitleSize,
                }]}>
                {primaryCue}
              </Text>
            )}
            {secondaryCue !== '' && (
              <Text style={[st.avSubSecond, {fontSize: Math.max(11, avPrefs.subtitleSize - 3)}]}>
                {secondaryCue}
              </Text>
            )}
          </View>
        )}

        {/* F01 控制栏(单击显隐) */}
        <View
          pointerEvents={controlsVisible && !locked ? 'box-none' : 'none'}
          style={[st.controls, {opacity: controlsVisible && !locked ? 1 : 0}]}>
          <Pressable
            style={st.miniTrack}
            onPress={seekByMiniPress}
            onLayout={e => {
              miniTrackWidthRef.current = e.nativeEvent.layout.width;
            }}>
            <View
              pointerEvents="none"
              style={[st.miniFill, {width: `${Math.round(pct * 100)}%` as DimensionValue}]}
            />
          </Pressable>
          <View style={st.ctrlRow} pointerEvents="box-none">
            <Pressable style={st.ctrlBtn} onPress={togglePlay} accessibilityLabel="播放暂停">
              <Text style={st.ctrlBtnTxt}>{playing ? '❚❚' : '▶'}</Text>
            </Pressable>
            <Text style={st.ctrlTime} numberOfLines={1}>
              {ctrlTimeText}
            </Text>
            <Pressable
              style={st.ctrlBtn}
              onPress={() => setTimeMode(m => (m === 'cur' ? 'rem' : 'cur'))}
              accessibilityLabel="时间显示切换">
              <Text style={st.ctrlBtnTxt}>{timeMode === 'cur' ? '当前' : '剩余'}</Text>
            </Pressable>
            <Pressable
              style={[st.ctrlBtn, holdActive ? st.ctrlBtnOn : null]}
              onPress={() => setSpeedModal(true)}
              accessibilityLabel="播放倍速">
              <Text style={[st.ctrlBtnTxt, holdActive ? st.ctrlBtnTxtOn : null]}>
                {formatRate(playbackRate)}
              </Text>
            </Pressable>
            <Pressable style={st.ctrlBtn} onPress={() => openAv('ratio')} accessibilityLabel="画面比例">
              <Text style={st.ctrlBtnTxt}>◱ 比例</Text>
            </Pressable>
            <Pressable style={st.ctrlBtn} onPress={() => openAv('audio')} accessibilityLabel="音轨">
              <Text style={[st.ctrlBtnTxt, audioTracks.length > 1 ? st.ctrlBtnTxtOn : null]}>
                ♫ 音轨{audioTracks.length > 0 ? audioTracks.length : ''}
              </Text>
            </Pressable>
            <Pressable style={st.ctrlBtn} onPress={() => openAv('sub')} accessibilityLabel="字幕">
              <Text style={[st.ctrlBtnTxt, externalSubs.length > 0 ? st.ctrlBtnTxtOn : null]}>
                字 字幕{externalSubs.length > 0 ? externalSubs.length : ''}
              </Text>
            </Pressable>
            <Pressable
              style={[st.ctrlBtn, castDevice ? st.ctrlBtnOn : null]}
              onPress={() => setCastModal(true)}
              accessibilityLabel="投屏">
              <Text style={[st.ctrlBtnTxt, castDevice ? st.ctrlBtnTxtOn : null]}>
                ▣ 投屏{castDevice ? ' · 已连' : ''}
              </Text>
            </Pressable>
            <Pressable
              style={[st.ctrlBtn, pipActive ? st.ctrlBtnOn : null]}
              onPress={togglePip}
              accessibilityLabel="画中画">
              <Text style={[st.ctrlBtnTxt, pipActive ? st.ctrlBtnTxtOn : null]}>PiP</Text>
            </Pressable>
          </View>
        </View>

        {/* F05 锁定遮罩: 仅保留解锁按钮 */}
        {locked && (
          <View style={st.lockVeil}>
            <Pressable style={st.unlockBtn} onPress={unlockGestures}>
              <Text style={st.unlockTxt}>🔒 点击解锁</Text>
            </Pressable>
          </View>
        )}
      </View>

      {/* 跳过按钮区(F06) */}
      <View style={st.skipRow}>
        {showSkipIntro ? (
          <Pressable style={[st.skipBtn, st.skipIntro]} onPress={doSkipIntro}>
            <Text style={st.skipTxt}>跳过片头 ›</Text>
          </Pressable>
        ) : (
          <View />
        )}
        {showSkipOutro && (
          <Pressable style={[st.skipBtn, st.skipOutro]} onPress={doSkipOutro}>
            <Text style={st.skipTxt}>跳过片尾 ›</Text>
          </Pressable>
        )}
      </View>

      {/* 进度条(带片头片尾标记, F01 拖拽/点击统一 seekTo) */}
      <View style={st.barWrap}>
        <Pressable style={st.barTrack} onPress={seekByPress}>
          <View
            style={[
              st.barIntro,
              cfg.introEnd > 0 ? {width: (cfg.introEnd / safeDur) * 300} : null,
            ]}
          />
          <View style={[st.barPlayed, {width: pct * 300}]} />
          {cfg.outroStart > 0 && (
            <View
              style={[
                st.barOutro,
                {
                  left: (cfg.outroStart / safeDur) * 300,
                  width: Math.max(0, 300 - (cfg.outroStart / safeDur) * 300),
                },
              ]}
            />
          )}
        </Pressable>
        <View style={st.barLabels}>
          <Text style={st.barLabel}>{leftLabel}</Text>
          <Text style={st.barLabel}>{rightLabel}</Text>
        </View>
      </View>

      <ScrollView
        style={st.scroll}
        contentContainerStyle={st.scrollContent}
        keyboardShouldPersistTaps="handled">
        {/* 片源面板 */}
        <View style={st.panel}>
          <Text style={st.panelTitle}>片源 · 本机 WebDAV / 直链</Text>
          <TextInput
            style={st.input}
            value={urlInput}
            placeholder="如 /夸克/4K(1).mp4 或 https://.../a.mp4"
            placeholderTextColor="#5a6472"
            onChangeText={setUrlInput}
          />
          <View style={st.cfgRow}>
            <TextInput
              style={[st.input, st.hostInput]}
              value={wdHost}
              placeholder="WebDAV 主机(可留空自动)"
              placeholderTextColor="#5a6472"
              onChangeText={setWdHost}
            />
            <TextInput
              style={st.portInput}
              value={wdPort}
              keyboardType="numeric"
              placeholder="5246"
              placeholderTextColor="#5a6472"
              onChangeText={setWdPort}
            />
          </View>
          <Pressable style={st.loadBtn} onPress={() => loadSource()}>
            <Text style={st.loadTxt}>载入并播放</Text>
          </Pressable>
          <Text style={st.hint}>
            自动检测主机：{resolveWebdavHost(wdStatus, wdHost) || '未检测'} · 凭据自动取自登录会话
          </Text>
        </View>

        {/* 片头片尾设置面板(F06, P3 单片优先) */}
        <View style={st.panel}>
          <View style={{flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between'}}>
            <Text style={st.panelTitle}>片头片尾标记({skipScopeLabel(skipScope)})</Text>
            {skipScope === 'file' ? (
              <Pressable style={st.cfgBtn} onPress={clearFileSkip}>
                <Text style={st.cfgBtnTxt}>清除本片</Text>
              </Pressable>
            ) : null}
          </View>
          <View style={st.cfgRow}>
            <Text style={st.cfgLabel}>片头结束(秒)</Text>
            <TextInput
              style={st.input}
              value={introText}
              keyboardType="numeric"
              placeholder="如 90"
              placeholderTextColor="#5a6472"
              onChangeText={setIntroText}
              onEndEditing={e => commitIntroText(e.nativeEvent.text)}
            />
            <Pressable style={st.cfgBtn} onPress={useCurrentAsIntro}>
              <Text style={st.cfgBtnTxt}>用当前时间</Text>
            </Pressable>
          </View>
          <View style={st.cfgRow}>
            <Text style={st.cfgLabel}>片尾开始(秒)</Text>
            <TextInput
              style={st.input}
              value={outroText}
              keyboardType="numeric"
              placeholder="如 165"
              placeholderTextColor="#5a6472"
              onChangeText={setOutroText}
              onEndEditing={e => commitOutroText(e.nativeEvent.text)}
            />
            <Pressable style={st.cfgBtn} onPress={useCurrentAsOutro}>
              <Text style={st.cfgBtnTxt}>用当前时间</Text>
            </Pressable>
          </View>
          <Pressable
            style={[st.autoRow, cfg.autoSkip ? st.autoOn : null]}
            onPress={() => applyCfg({...cfgRef.current, autoSkip: !cfg.autoSkip})}>
            <Text style={st.cfgLabel}>自动跳过片头片尾</Text>
            <Text style={st.autoVal}>{cfg.autoSkip ? '开' : '关'}</Text>
          </Pressable>
        </View>

        {/* F02/F03/F07/F08 偏好设置(持久化) */}
        <View style={st.panel}>
          <Text style={st.panelTitle}>手势与续播设置(持久化)</Text>
          <View style={st.cfgRow}>
            <Text style={st.cfgLabel}>双击快进/快退(秒)</Text>
            <TextInput
              style={[st.input, st.numInput]}
              value={jumpText}
              keyboardType="numeric"
              placeholder="10"
              placeholderTextColor="#5a6472"
              onChangeText={setJumpText}
              onEndEditing={e => commitJumpText(e.nativeEvent.text)}
            />
            <Text style={st.rangeHint}>1–60</Text>
          </View>
          <View style={st.cfgRow}>
            <Text style={st.cfgLabel}>长按临时倍速</Text>
            <View style={st.stepper}>
              <Pressable style={st.stepBtn} onPress={() => changeHoldRate(-1)}>
                <Text style={st.stepTxt}>−</Text>
              </Pressable>
              <Text style={st.stepVal}>{formatRate(prefs.holdRate)}</Text>
              <Pressable style={st.stepBtn} onPress={() => changeHoldRate(1)}>
                <Text style={st.stepTxt}>＋</Text>
              </Pressable>
            </View>
            <Text style={st.rangeHint}>2–8x</Text>
          </View>
          <View style={st.cfgRow}>
            <Text style={st.cfgLabel}>播放倍速</Text>
            <Pressable style={st.cfgBtn} onPress={() => setSpeedModal(true)}>
              <Text style={st.cfgBtnTxt}>{formatRate(playbackRate)} · 设置</Text>
            </Pressable>
            <Text style={st.rangeHint}>记住 {prefs.rememberRate ? '开' : '关'}</Text>
          </View>
          <View style={st.cfgRow}>
            <Text style={st.cfgLabel}>续播策略</Text>
            <View style={st.chipRow}>
              {(['ask', 'resume', 'replay'] as ResumePolicy[]).map(p => (
                <Pressable
                  key={p}
                  style={[st.chip, prefs.resumePolicy === p ? st.chipOn : null]}
                  onPress={() => setResumePolicy(p)}>
                  <Text style={[st.chipTxt, prefs.resumePolicy === p ? st.chipTxtOn : null]}>
                    {p === 'ask' ? '询问' : p === 'resume' ? '续播' : '重播'}
                  </Text>
                </Pressable>
              ))}
            </View>
          </View>
          <Pressable
            style={[st.autoRow, prefs.autoPip ? st.autoOn : null]}
            onPress={toggleAutoPip}>
            <Text style={st.cfgLabel}>退后台自动进入画中画</Text>
            <Text style={st.autoVal}>{prefs.autoPip ? '开' : '关'}</Text>
          </Pressable>
        </View>
      </ScrollView>

      {/* F03 倍速弹窗(选择 + 记住倍速) */}
      <Modal
        transparent
        visible={speedModal}
        animationType="fade"
        onRequestClose={() => setSpeedModal(false)}>
        <View style={st.modalMask}>
          <View style={st.modalBox}>
            <Text style={st.modalTitle}>播放倍速</Text>
            <Text style={st.modalDesc}>
              当前 {formatRate(playbackRate)} · 长按临时 {formatRate(clampHoldRate(prefs.holdRate))}
            </Text>
            <View style={st.speedGrid}>
              {SPEED_OPTIONS.map(v => {
                const on = Math.abs(rate - v) < 0.001;
                return (
                  <Pressable
                    key={v}
                    style={[st.speedChip, on ? st.speedChipOn : null]}
                    onPress={() => selectRate(v)}>
                    <Text style={[st.speedChipTxt, on ? st.speedChipTxtOn : null]}>
                      {formatRate(v)}
                    </Text>
                  </Pressable>
                );
              })}
            </View>
            <Pressable
              style={[st.autoRow, prefs.rememberRate ? st.autoOn : null]}
              onPress={toggleRememberRate}>
              <Text style={st.cfgLabel}>记住倍速</Text>
              <Text style={st.autoVal}>{prefs.rememberRate ? '开' : '关'}</Text>
            </Pressable>
            <Pressable style={st.loadBtn} onPress={() => setSpeedModal(false)}>
              <Text style={st.loadTxt}>完成</Text>
            </Pressable>
          </View>
        </View>
      </Modal>

      {/* F10/F13/F14/F15 音轨与字幕设置弹窗 */}
      <Modal
        transparent
        visible={avModal}
        animationType="fade"
        onRequestClose={() => setAvModal(false)}>
        <View style={st.modalMask}>
          <View style={st.modalBox}>
            <Text style={st.modalTitle}>音轨 · 字幕 · 画面</Text>
            <View style={st.avTabs}>
              {([
                ['ratio', '画面'],
                ['audio', '音轨'],
                ['sub', '字幕'],
                ['more', '扩展'],
              ] as Array<['ratio' | 'audio' | 'sub' | 'more', string]>).map(([k, label]) => (
                <Pressable
                  key={k}
                  style={[st.avTab, avTab === k ? st.avTabOn : null]}
                  onPress={() => setAvTab(k)}>
                  <Text style={[st.avTabTxt, avTab === k ? st.avTabTxtOn : null]}>{label}</Text>
                </Pressable>
              ))}
            </View>

            {avTab === 'ratio' && (
              <View>
                <Text style={st.modalDesc}>F10 画面比例（即时生效并持久化）</Text>
                <View style={st.speedGrid}>
                  {([
                    ['default', '默认 contain'],
                    ['stretch', '拉伸 stretch'],
                    ['filling', '填充 cover'],
                  ] as Array<[AvPrefs['aspectRatio'], string]>).map(([k, label]) => (
                    <Pressable
                      key={k}
                      style={[st.speedChip, avPrefs.aspectRatio === k ? st.speedChipOn : null]}
                      onPress={() => {
                        applyAvPrefs({...avPrefs, aspectRatio: k});
                        showOsd('画面比例 · ' + label);
                      }}>
                      <Text style={[st.speedChipTxt, avPrefs.aspectRatio === k ? st.speedChipTxtOn : null]}>
                        {label}
                      </Text>
                    </Pressable>
                  ))}
                </View>
                <Text style={st.hint}>F11 色彩均衡与 F12 硬解需 Android 原生扩展，见「扩展」页。</Text>
              </View>
            )}

            {avTab === 'audio' && (
              <ScrollView style={st.avScroll}>
                <Text style={st.modalDesc}>
                  F13 音轨（内核枚举 {audioTracks.length} 条；音频直通需原生扩展）
                </Text>
                {audioTracks.length === 0 && <Text style={st.hint}>当前片源未上报多音轨</Text>}
                {audioTracks.map((t, i) => (
                  <Pressable
                    key={i}
                    style={[st.cfgRow, selectedAudioIndex === i ? st.avRowOn : null]}
                    onPress={() => {
                      setSelectedAudioIndex(i);
                      showOsd('音轨 · ' + (t.title || '轨道 ' + (i + 1)));
                    }}>
                    <Text style={st.cfgLabel} numberOfLines={1}>
                      {t.title || '轨道 ' + (i + 1)}{t.language ? ' · ' + t.language : ''}
                    </Text>
                    <Text style={st.rangeHint}>{selectedAudioIndex === i ? '✓' : ''}</Text>
                  </Pressable>
                ))}
                <View style={st.cfgRow}>
                  <Text style={st.cfgLabel}>音频延迟 {avPrefs.audioDelayMs >= 0 ? '+' : ''}{avPrefs.audioDelayMs} ms</Text>
                  <View style={st.stepper}>
                    <Pressable style={st.stepBtn}
                      onPress={() => applyAvPrefs({...avPrefs, audioDelayMs: clampAudioDelay(avPrefs.audioDelayMs - 100)})}>
                      <Text style={st.stepTxt}>−</Text>
                    </Pressable>
                    <Pressable style={st.stepBtn}
                      onPress={() => applyAvPrefs({...avPrefs, audioDelayMs: clampAudioDelay(avPrefs.audioDelayMs + 100)})}>
                      <Text style={st.stepTxt}>＋</Text>
                    </Pressable>
                  </View>
                </View>
                <Text style={st.hint}>
                  延迟值已持久化，供后续原生音频渲染层读取；当前 ExoPlayer JS API 无统一延迟参数。
                </Text>
                <View style={st.cfgRow}>
                  <Text style={st.cfgLabel}>声道偏好</Text>
                  <View style={st.chipRow}>
                    {(['default', 'stereo', 'mono'] as AudioChannelPref[]).map(c => (
                      <Pressable
                        key={c}
                        style={[st.chip, avPrefs.audioChannel === c ? st.chipOn : null]}
                        onPress={() => applyAvPrefs({...avPrefs, audioChannel: c})}>
                        <Text style={[st.chipTxt, avPrefs.audioChannel === c ? st.chipTxtOn : null]}>
                          {c === 'default' ? '跟随片源' : c === 'stereo' ? '立体声' : '单声道'}
                        </Text>
                      </Pressable>
                    ))}
                  </View>
                </View>
              </ScrollView>
            )}

            {avTab === 'sub' && (
              <ScrollView style={st.avScroll}>
                <Text style={st.modalDesc}>F14 外置字幕自动加载（同名 / 全部 / 关闭）</Text>
                <View style={st.chipRow}>
                  {(['same', 'all', 'off'] as SubtitleAutoLoad[]).map(m => (
                    <Pressable
                      key={m}
                      style={[st.chip, avPrefs.subtitleAutoLoad === m ? st.chipOn : null]}
                      onPress={() => {
                        applyAvPrefs({...avPrefs, subtitleAutoLoad: m});
                        refreshExternalSubtitles(m);
                        showOsd('外置字幕 · ' + (m === 'same' ? '同名' : m === 'all' ? '全部' : '关闭'));
                      }}>
                      <Text style={[st.chipTxt, avPrefs.subtitleAutoLoad === m ? st.chipTxtOn : null]}>
                        {m === 'same' ? '同名' : m === 'all' ? '全部' : '关闭'}
                      </Text>
                    </Pressable>
                  ))}
                </View>
                <Text style={st.modalDesc}>
                  F15 字幕轨道（外置 {externalSubs.length} · 内嵌 {embeddedTextTracks.length}）
                </Text>
                {avPrefs.subtitleAutoLoad === 'off' && <Text style={st.hint}>已关闭外置字幕自动加载</Text>}
                {textTrackOptions.map((tr, i) => (
                  <Pressable
                    key={'tt-' + i + '-' + tr.index}
                    style={[st.cfgRow, selectedTextIndex === i ? st.avRowOn : null]}
                    onPress={() => selectTextTrack(i)}>
                    <Text style={st.cfgLabel} numberOfLines={1}>{tr.title}</Text>
                    <Text style={st.rangeHint}>{selectedTextIndex === i ? '✓' : tr.language}</Text>
                  </Pressable>
                ))}
                {textTrackOptions.length === 0 && (
                  <Text style={st.hint}>未发现字幕轨道</Text>
                )}
                <View style={st.cfgRow}>
                  <Text style={st.cfgLabel}>副字幕（自绘叠层）</Text>
                  <Pressable
                    style={[st.autoRow, avPrefs.secondarySubtitle ? st.autoOn : null]}
                    onPress={() => {
                      const next = {...avPrefs, secondarySubtitle: !avPrefs.secondarySubtitle};
                      applyAvPrefs(next);
                      if (next.secondarySubtitle && selectedTextIndex !== null) {
                        const sub = pickOverlaySub(selectedTextIndex, embeddedTextTracks, externalSubs);
                        loadOverlayCues(externalSubs, sub);
                      } else {
                        primaryCuesRef.current = [];
                        secondaryCuesRef.current = [];
                        setPrimaryCue('');
                        setSecondaryCue('');
                      }
                    }}>
                    <Text style={st.autoVal}>{avPrefs.secondarySubtitle ? '开' : '关'}</Text>
                  </Pressable>
                </View>
                <View style={st.cfgRow}>
                  <Text style={st.cfgLabel}>字号 {avPrefs.subtitleSize}px</Text>
                  <View style={st.stepper}>
                    <Pressable style={st.stepBtn}
                      onPress={() => applyAvPrefs({...avPrefs, subtitleSize: Math.max(10, avPrefs.subtitleSize - 2)})}>
                      <Text style={st.stepTxt}>−</Text>
                    </Pressable>
                    <Pressable style={st.stepBtn}
                      onPress={() => applyAvPrefs({...avPrefs, subtitleSize: Math.min(30, avPrefs.subtitleSize + 2)})}>
                      <Text style={st.stepTxt}>＋</Text>
                    </Pressable>
                  </View>
                </View>
                <View style={st.cfgRow}>
                  <Text style={st.cfgLabel}>底部位置 {avPrefs.subtitleBottom}px</Text>
                  <View style={st.stepper}>
                    <Pressable style={st.stepBtn}
                      onPress={() => applyAvPrefs({...avPrefs, subtitleBottom: Math.max(0, avPrefs.subtitleBottom - 4)})}>
                      <Text style={st.stepTxt}>−</Text>
                    </Pressable>
                    <Pressable style={st.stepBtn}
                      onPress={() => applyAvPrefs({...avPrefs, subtitleBottom: Math.min(80, avPrefs.subtitleBottom + 4)})}>
                      <Text style={st.stepTxt}>＋</Text>
                    </Pressable>
                  </View>
                </View>
                <View style={st.cfgRow}>
                  <Text style={st.cfgLabel}>主字幕颜色</Text>
                  <View style={st.chipRow}>
                    {(['#ffffff', '#ffd06b', '#7fe3ff'] as const).map(c => (
                      <Pressable
                        key={c}
                        style={[st.chip, avPrefs.subtitleColor === c ? st.chipOn : null]}
                        onPress={() => {
                          const next = {...avPrefs, subtitleColor: c};
                          applyAvPrefs(next);
                          if (selectedTextIndex !== null) {
                            const sub = pickOverlaySub(selectedTextIndex, embeddedTextTracks, externalSubs);
                            loadOverlayCues(externalSubs, sub);
                          }
                        }}>
                        <Text style={[st.chipTxt, avPrefs.subtitleColor === c ? st.chipTxtOn : null]}>
                          {c === '#ffffff' ? '白' : c === '#ffd06b' ? '暖黄' : '冰蓝'}
                        </Text>
                      </Pressable>
                    ))}
                  </View>
                </View>
                <Pressable style={st.loadBtn} onPress={() => setOnlineSubVisible(true)}>
                  <Text style={st.loadTxt}>F16 在线字幕搜索（中文源优先）</Text>
                </Pressable>
                <Text style={st.hint}>
                  彩色主字幕与副字幕自动切换为 SRT/VTT 自绘叠层；ASS 样式覆盖需后续扩展。
                </Text>
              </ScrollView>
            )}

            {avTab === 'more' && (
              <ScrollView style={st.avScroll}>
                <Text style={st.modalDesc}>F11 色彩均衡 / F12 硬解（仅保存偏好）</Text>
                {(['brightness', 'contrast', 'saturation', 'hue', 'gamma'] as const).map(k => (
                  <View key={k} style={st.cfgRow}>
                    <Text style={st.cfgLabel}>{k}</Text>
                    <Text style={st.rangeHint}>{avPrefs.eq[k]}</Text>
                  </View>
                ))}
                <Text style={st.hint}>
                  F11 需 Android ExoPlayer 视频效果管线；F12 需 Kotlin MediaCodec 能力探测；
                  F16 在线字幕与 F22 设备发现骨架已提供；F17 磁盘缓存、F18 画质/302、F20 队列、F21 截图/GIF 属后续分期。
                  F23 分季选集已在媒体库详情页提供。
                </Text>
              </ScrollView>
            )}

            <Pressable style={st.loadBtn} onPress={() => setAvModal(false)}>
              <Text style={st.loadTxt}>完成</Text>
            </Pressable>
          </View>
        </View>
      </Modal>

      {/* F07 续播询问弹窗 */}
      <Modal
        transparent
        visible={resumeModal.visible}
        animationType="fade"
        onRequestClose={closeResumeModal}>
        <View style={st.modalMask}>
          <View style={st.modalBox}>
            <Text style={st.modalTitle}>继续播放？</Text>
            <Text style={st.modalDesc}>
              上次看到 {fmt(resumeModal.saved)}，是否从该位置继续？
            </Text>
            <View style={st.modalBtns}>
              <Pressable style={st.modalBtn} onPress={resumeFromModal}>
                <Text style={st.modalBtnTxt}>续播</Text>
              </Pressable>
              <Pressable style={st.modalBtn} onPress={replayFromModal}>
                <Text style={st.modalBtnTxt}>重播</Text>
              </Pressable>
            </View>
          </View>
        </View>
      </Modal>

      {/* F16 在线字幕搜索弹窗 */}
      <OnlineSubtitleSheet
        visible={onlineSubVisible}
        videoPath={normalizeStatePath(sourcePath || uriRef.current)}
        onClose={() => setOnlineSubVisible(false)}
        onMounted={name => {
          refreshExternalSubtitles('same');
          showOsd('在线字幕已挂载 · ' + name);
        }}
      />

      {/* F22 投屏入口与设备发现骨架 */}
      <CastSheet
        visible={castModal}
        videoPath={normalizeStatePath(sourcePath || uriRef.current)}
        onClose={() => setCastModal(false)}
        onConnected={d => setCastDevice(d)}
      />
    </View>
  );
}

const st = StyleSheet.create({
  root: {flex: 1, backgroundColor: '#000'},
  topBar: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingTop: 44,
    paddingBottom: 8,
    paddingHorizontal: 14,
    backgroundColor: 'rgba(255,255,255,0.04)',
  },
  backBtn: {minWidth: 64},
  backTxt: {color: '#fff', fontSize: 15},
  title: {flex: 1, textAlign: 'center', color: '#fff', fontSize: 15, fontWeight: '600'},
  topActions: {flexDirection: 'row', alignItems: 'center', minWidth: 64, justifyContent: 'flex-end'},
  castBadge: {position: 'absolute', top: 108, left: 14, right: 14, alignSelf: 'flex-start',
    backgroundColor: 'rgba(0,0,0,0.62)', borderWidth: 1, borderColor: 'rgba(255,148,71,0.45)',
    borderRadius: 8, paddingHorizontal: 9, paddingVertical: 4, maxWidth: 260},
  castBadgeTxt: {color: '#ffb37a', fontSize: 11},
  iconBtn: {
    width: 30,
    height: 30,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.08)',
    backgroundColor: 'rgba(255,255,255,0.05)',
    alignItems: 'center',
    justifyContent: 'center',
    marginLeft: 6,
  },
  iconBtnActive: {
    borderColor: 'rgba(255,157,61,0.45)',
    backgroundColor: 'rgba(255,157,61,0.16)',
  },
  iconTxt: {color: '#9aa3af', fontSize: 13},
  iconTxtActive: {color: '#FF9D3D'},
  infoBar: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    paddingHorizontal: 14,
    paddingBottom: 8,
    paddingTop: 2,
    backgroundColor: 'rgba(255,255,255,0.04)',
  },
  infoItem: {color: '#9aa3af', fontSize: 10.5},
  infoVal: {color: '#cfd8e3', fontWeight: '600'},
  stage: {
    height: 200,
    marginHorizontal: 14,
    marginTop: 10,
    borderRadius: 14,
    backgroundColor: '#0b0f14',
    alignItems: 'center',
    justifyContent: 'center',
    overflow: 'hidden',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.08)',
  },
  stagePlaceholder: {alignItems: 'center', justifyContent: 'center', paddingHorizontal: 20},
  stageTime: {color: '#fff', fontSize: 22, fontWeight: '700'},
  stageHint: {color: '#8a93a0', fontSize: 12, marginTop: 8, textAlign: 'center'},
  centerWrap: {
    position: 'absolute',
    left: 0,
    right: 0,
    top: 0,
    bottom: 0,
    alignItems: 'center',
    justifyContent: 'center',
  },
  centerPlay: {
    width: 58,
    height: 58,
    borderRadius: 29,
    backgroundColor: 'rgba(0,0,0,0.55)',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.26)',
    alignItems: 'center',
    justifyContent: 'center',
  },
  centerPlayTxt: {color: '#fff', fontSize: 22},
  hudWrap: {position: 'absolute', left: 0, right: 0, top: 16, alignItems: 'center'},
  hud: {
    width: 120,
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 12,
    backgroundColor: 'rgba(0,0,0,0.76)',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.08)',
  },
  hudTitle: {color: '#9aa3af', fontSize: 11, marginBottom: 6, textAlign: 'center'},
  hudTrack: {
    height: 5,
    borderRadius: 3,
    backgroundColor: 'rgba(255,255,255,0.16)',
    overflow: 'hidden',
  },
  hudFill: {height: '100%', backgroundColor: '#FF9D3D'},
  osdWrap: {
    position: 'absolute',
    left: 0,
    right: 0,
    top: 0,
    bottom: 0,
    alignItems: 'center',
    justifyContent: 'center',
  },
  osd: {
    maxWidth: '90%',
    paddingHorizontal: 18,
    paddingVertical: 8,
    borderRadius: 22,
    backgroundColor: 'rgba(0,0,0,0.74)',
    borderWidth: 1,
    borderColor: 'rgba(255,157,61,0.5)',
  },
  osdTxt: {color: '#FF9D3D', fontSize: 14, fontWeight: '600', textAlign: 'center'},
  controls: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    paddingTop: 26,
    paddingHorizontal: 12,
    paddingBottom: 10,
    backgroundColor: 'rgba(0,0,0,0.72)',
  },
  miniTrack: {
    height: 14,
    borderRadius: 7,
    backgroundColor: 'rgba(255,255,255,0.18)',
    overflow: 'hidden',
    marginBottom: 6,
    justifyContent: 'center',
  },
  miniFill: {height: 4, backgroundColor: '#FF9D3D'},
  ctrlRow: {flexDirection: 'row', alignItems: 'center'},
  ctrlBtn: {
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.08)',
    backgroundColor: 'rgba(255,255,255,0.05)',
    borderRadius: 8,
    paddingHorizontal: 7,
    paddingVertical: 5,
    marginLeft: 6,
  },
  ctrlBtnOn: {
    borderColor: 'rgba(255,157,61,0.45)',
    backgroundColor: 'rgba(255,157,61,0.16)',
  },
  ctrlBtnTxt: {color: '#fff', fontSize: 11},
  ctrlBtnTxtOn: {color: '#FF9D3D'},
  ctrlTime: {
    flex: 1,
    textAlign: 'center',
    color: '#cfd8e3',
    fontSize: 11.5,
    fontVariant: ['tabular-nums'],
  },
  lockVeil: {
    position: 'absolute',
    left: 0,
    right: 0,
    top: 0,
    bottom: 0,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: 'rgba(0,0,0,0.28)',
  },
  unlockBtn: {
    paddingHorizontal: 16,
    paddingVertical: 8,
    borderRadius: 20,
    backgroundColor: 'rgba(0,0,0,0.7)',
    borderWidth: 1,
    borderColor: 'rgba(255,157,61,0.45)',
  },
  unlockTxt: {color: '#FF9D3D', fontSize: 13, fontWeight: '600'},
  skipRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    minHeight: 44,
    paddingHorizontal: 14,
    marginTop: 8,
  },
  skipBtn: {
    paddingHorizontal: 16,
    paddingVertical: 9,
    borderRadius: 20,
    backgroundColor: 'rgba(255,157,61,0.16)',
    borderWidth: 1,
    borderColor: 'rgba(255,157,61,0.45)',
  },
  skipIntro: {alignSelf: 'flex-start'},
  skipOutro: {alignSelf: 'flex-end'},
  skipTxt: {color: '#FF9D3D', fontSize: 14, fontWeight: '600'},
  barWrap: {marginTop: 10, paddingHorizontal: 14},
  barTrack: {
    width: 300,
    height: 22,
    justifyContent: 'center',
    backgroundColor: 'rgba(255,255,255,0.10)',
    borderRadius: 11,
    overflow: 'hidden',
  },
  barPlayed: {position: 'absolute', left: 0, top: 0, bottom: 0, backgroundColor: '#FF9D3D'},
  barIntro: {position: 'absolute', left: 0, top: 0, bottom: 0, backgroundColor: 'rgba(255,178,122,0.28)'},
  barOutro: {position: 'absolute', top: 0, bottom: 0, backgroundColor: 'rgba(255,90,90,0.25)'},
  barLabels: {width: 300, flexDirection: 'row', justifyContent: 'space-between', marginTop: 4},
  barLabel: {color: '#8a93a0', fontSize: 11, fontVariant: ['tabular-nums']},
  scroll: {flex: 1, marginTop: 8},
  scrollContent: {paddingBottom: 24},
  panel: {
    marginHorizontal: 14,
    marginTop: 12,
    padding: 14,
    borderRadius: 14,
    backgroundColor: 'rgba(255,255,255,0.05)',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.08)',
  },
  panelTitle: {color: '#cfd6df', fontSize: 13, fontWeight: '600', marginBottom: 10},
  cfgRow: {flexDirection: 'row', alignItems: 'center', marginBottom: 10},
  cfgLabel: {color: '#9aa3af', fontSize: 13},
  input: {
    flex: 1,
    marginLeft: 10,
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 8,
    backgroundColor: 'rgba(255,255,255,0.08)',
    color: '#fff',
    fontSize: 14,
  },
  hostInput: {marginLeft: 0},
  numInput: {flex: 0, width: 80},
  portInput: {
    width: 68,
    marginLeft: 8,
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 8,
    backgroundColor: 'rgba(255,255,255,0.08)',
    color: '#fff',
    fontSize: 14,
  },
  cfgBtn: {
    marginLeft: 10,
    paddingHorizontal: 10,
    paddingVertical: 7,
    borderRadius: 8,
    backgroundColor: 'rgba(255,157,61,0.16)',
  },
  cfgBtnTxt: {color: '#FF9D3D', fontSize: 12},
  rangeHint: {color: '#6b7582', fontSize: 11, marginLeft: 8},
  stepper: {flexDirection: 'row', alignItems: 'center', marginLeft: 10},
  stepBtn: {
    width: 28,
    height: 28,
    borderRadius: 8,
    backgroundColor: 'rgba(255,157,61,0.16)',
    alignItems: 'center',
    justifyContent: 'center',
  },
  stepTxt: {color: '#FF9D3D', fontSize: 16, fontWeight: '700', lineHeight: 18},
  stepVal: {
    minWidth: 46,
    textAlign: 'center',
    color: '#FF9D3D',
    fontSize: 13,
    fontWeight: '700',
  },
  chipRow: {flexDirection: 'row', alignItems: 'center', marginLeft: 10},
  chip: {
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 8,
    backgroundColor: 'rgba(255,255,255,0.06)',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.08)',
    marginRight: 8,
  },
  chipOn: {
    backgroundColor: 'rgba(255,157,61,0.16)',
    borderColor: 'rgba(255,157,61,0.45)',
  },
  chipTxt: {color: '#9aa3af', fontSize: 12},
  chipTxtOn: {color: '#FF9D3D', fontWeight: '700'},
  loadBtn: {
    paddingVertical: 9,
    borderRadius: 9,
    backgroundColor: 'rgba(255,157,61,0.22)',
    borderWidth: 1,
    borderColor: 'rgba(255,157,61,0.45)',
    alignItems: 'center',
  },
  loadTxt: {color: '#FF9D3D', fontSize: 14, fontWeight: '700'},
  hint: {color: '#6b7582', fontSize: 11, marginTop: 8},
  autoRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingVertical: 10,
    paddingHorizontal: 12,
    borderRadius: 10,
    backgroundColor: 'rgba(255,255,255,0.05)',
    marginTop: 4,
  },
  autoOn: {backgroundColor: 'rgba(103,217,154,0.12)'},
  autoVal: {color: '#FF9D3D', fontSize: 13, fontWeight: '700'},
  modalMask: {
    flex: 1,
    backgroundColor: 'rgba(0,0,0,0.72)',
    alignItems: 'center',
    justifyContent: 'center',
    padding: 20,
  },
  modalBox: {
    width: '100%',
    maxWidth: 340,
    borderRadius: 16,
    backgroundColor: '#151a23',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.08)',
    padding: 20,
  },
  modalTitle: {color: '#fff', fontSize: 15, fontWeight: '600', marginBottom: 8},
  modalDesc: {color: '#9aa3af', fontSize: 12.5, lineHeight: 20, marginBottom: 14},
  modalBtns: {flexDirection: 'row', marginHorizontal: -4},
  modalBtn: {
    flex: 1,
    marginHorizontal: 4,
    paddingVertical: 9,
    borderRadius: 9,
    borderWidth: 1,
    borderColor: 'rgba(255,157,61,0.45)',
    backgroundColor: 'rgba(255,157,61,0.16)',
    alignItems: 'center',
  },
  modalBtnTxt: {color: '#FF9D3D', fontSize: 13, fontWeight: '600'},
  speedGrid: {flexDirection: 'row', flexWrap: 'wrap', marginBottom: 6},
  speedChip: {
    paddingHorizontal: 12,
    paddingVertical: 7,
    borderRadius: 9,
    backgroundColor: 'rgba(255,255,255,0.06)',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.08)',
    marginRight: 8,
    marginBottom: 8,
  },
  speedChipOn: {
    backgroundColor: 'rgba(255,157,61,0.16)',
    borderColor: 'rgba(255,157,61,0.45)',
  },
  speedChipTxt: {color: '#cfd6df', fontSize: 12},
  speedChipTxtOn: {color: '#FF9D3D', fontWeight: '700'},
  avTabs: {flexDirection: 'row', marginBottom: 10},
  avTab: {
    flex: 1, paddingVertical: 6, borderRadius: 8, alignItems: 'center',
    borderWidth: 1, borderColor: 'rgba(255,255,255,0.08)', backgroundColor: 'rgba(255,255,255,0.04)',
  },
  avTabOn: {borderColor: 'rgba(255,157,61,0.5)', backgroundColor: 'rgba(255,157,61,0.16)'},
  avTabTxt: {color: '#9aa3af', fontSize: 12},
  avTabTxtOn: {color: '#FF9D3D', fontWeight: '700'},
  avScroll: {maxHeight: 340},
  avRowOn: {backgroundColor: 'rgba(255,157,61,0.12)', borderRadius: 8, paddingHorizontal: 8},
  avSubWrap: {
    position: 'absolute', left: 24, right: 24, alignItems: 'center', pointerEvents: 'none',
  },
  avSubMain: {
    color: '#fff', fontWeight: '600', textAlign: 'center',
    textShadowColor: '#000', textShadowOffset: {width: 0, height: 1}, textShadowRadius: 3,
  },
  avSubSecond: {
    color: '#ffe0a8', textAlign: 'center', marginTop: 3,
    textShadowColor: '#000', textShadowOffset: {width: 0, height: 1}, textShadowRadius: 3,
  },
});
