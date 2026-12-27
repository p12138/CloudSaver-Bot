// avSettings.ts —— F10/F13/F14/F15/F19 音轨与字幕纯逻辑(可单测)
export type AspectRatioMode = 'default' | 'stretch' | 'filling';
export type SubtitleAutoLoad = 'same' | 'all' | 'off';
export type AudioChannelPref = 'default' | 'stereo' | 'mono';
export type HwAccelMode = 'auto' | 'on' | 'off';

export interface MediaSubtitleTrack {
  name: string;
  path: string;
  url: string;
  title: string;
  language: string;
  type: string;
  match?: string;
}

export interface SubtitleCue {
  start: number;
  end: number;
  text: string;
}

export interface AvPrefs {
  aspectRatio: AspectRatioMode;
  audioDelayMs: number;
  audioChannel: AudioChannelPref;
  audioPassthrough: boolean;
  subtitleAutoLoad: SubtitleAutoLoad;
  subtitleSize: number; // 10..30
  subtitleBottom: number; // 0..80
  subtitleOpacity: number; // 0.3..1
  subtitleColor: string;
  secondarySubtitle: boolean;
  hwAccel: HwAccelMode;
  eq: {brightness: number; contrast: number; saturation: number; hue: number; gamma: number};
}

export const SUBTITLE_COLORS = ['#ffffff', '#ffd06b', '#7fe3ff'];
export const DEFAULT_AV_PREFS: AvPrefs = {
  aspectRatio: 'default',
  audioDelayMs: 0,
  audioChannel: 'default',
  audioPassthrough: false,
  subtitleAutoLoad: 'same',
  subtitleSize: 16,
  subtitleBottom: 14,
  subtitleOpacity: 1,
  subtitleColor: '#ffffff',
  secondarySubtitle: false,
  hwAccel: 'auto',
  eq: {brightness: 0, contrast: 0, saturation: 0, hue: 0, gamma: 0},
};

function num(v: any, fallback: number, min: number, max: number): number {
  const n = Number(v);
  if (!Number.isFinite(n)) return fallback;
  return Math.min(max, Math.max(min, n));
}

export function clampAudioDelay(v: any): number {
  return Math.round(num(v, 0, -5000, 5000) / 50) * 50;
}

export function normalizeAvPrefs(raw: any): AvPrefs {
  const o = raw && typeof raw === 'object' ? raw : {};
  const eq = o.eq && typeof o.eq === 'object' ? o.eq : {};
  return {
    aspectRatio: o.aspectRatio === 'stretch' || o.aspectRatio === 'filling' ? o.aspectRatio : 'default',
    audioDelayMs: clampAudioDelay(o.audioDelayMs),
    audioChannel: o.audioChannel === 'stereo' || o.audioChannel === 'mono' ? o.audioChannel : 'default',
    audioPassthrough: o.audioPassthrough === true,
    subtitleAutoLoad: o.subtitleAutoLoad === 'all' || o.subtitleAutoLoad === 'off' ? o.subtitleAutoLoad : 'same',
    subtitleSize: Math.round(num(o.subtitleSize, 16, 10, 30)),
    subtitleBottom: Math.round(num(o.subtitleBottom, 14, 0, 80)),
    subtitleOpacity: Math.round(num(o.subtitleOpacity, 1, 0.3, 1) * 100) / 100,
    subtitleColor: SUBTITLE_COLORS.indexOf(o.subtitleColor) >= 0 ? o.subtitleColor : '#ffffff',
    secondarySubtitle: o.secondarySubtitle === true,
    hwAccel: o.hwAccel === 'on' || o.hwAccel === 'off' ? o.hwAccel : 'auto',
    eq: {
      brightness: Math.round(num(eq.brightness, 0, -100, 100)),
      contrast: Math.round(num(eq.contrast, 0, -100, 100)),
      saturation: Math.round(num(eq.saturation, 0, -100, 100)),
      hue: Math.round(num(eq.hue, 0, -100, 100)),
      gamma: Math.round(num(eq.gamma, 0, -100, 100)),
    },
  };
}

export function ratioToResizeMode(mode: AspectRatioMode): 'contain' | 'stretch' | 'cover' {
  return mode === 'stretch' ? 'stretch' : mode === 'filling' ? 'cover' : 'contain';
}

export function subtitleOverlayEnabled(prefs: AvPrefs): boolean {
  return prefs.secondarySubtitle || prefs.subtitleColor !== '#ffffff';
}

export function selectTrackByIndex(index: number | null): {type: 'index'; value: number} | {type: 'disabled'} {
  return typeof index === 'number' && Number.isFinite(index) && index >= 0
    ? {type: 'index', value: index}
    : {type: 'disabled'};
}

export function buildTextTracks(rows: MediaSubtitleTrack[]): any[] {
  return (rows || []).filter(r => r && r.url && r.type).map(r => ({
    title: r.title || r.name,
    language: (r.language || 'en') as any,
    type: r.type as any,
    uri: r.url,
  }));
}

function parseStamp(s: string): number {
  const m = /(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})/.exec(s || '');
  if (m) {
    return Number(m[1]) * 3600 + Number(m[2]) * 60 + Number(m[3]) + Number(m[4].padEnd(3, '0')) / 1000;
  }
  const mm = /(\d{1,2}):(\d{2})[,.](\d{1,3})/.exec(s || '');
  if (mm) {
    return Number(mm[1]) * 60 + Number(mm[2]) + Number(mm[3].padEnd(3, '0')) / 1000;
  }
  const ss = /^(\d{1,3})[,.](\d{1,3})$/.exec((s || '').trim());
  if (ss) {
    return Number(ss[1]) + Number(ss[2].padEnd(3, '0')) / 1000;
  }
  return -1;
}

function cleanCueText(lines: string[]): string {
  return lines
    .map(l => l.replace(/<[^>]+>/g, '').replace(/\{\\[^}]*\}/g, '').trim())
    .filter(Boolean)
    .join('\n')
    .trim();
}

export function parseSubtitleCues(raw: string): SubtitleCue[] {
  const src = String(raw || '').replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n');
  const blocks = src.split(/\n\s*\n/);
  const cues: SubtitleCue[] = [];
  for (const block of blocks) {
    const lines = block.split('\n');
    const ti = lines.findIndex(l => /-->/.test(l));
    if (ti < 0) continue;
    const parts = lines[ti].split('-->');
    if (parts.length < 2) continue;
    const start = parseStamp(parts[0]);
    const end = parseStamp(parts[1].trim().split(/\s+/)[0]);
    if (start < 0 || end <= start) continue;
    const text = cleanCueText(lines.slice(ti + 1));
    if (!text) continue;
    cues.push({start, end, text});
  }
  cues.sort((a, b) => a.start - b.start);
  return cues;
}

export function cueAtTime(cues: SubtitleCue[], time: number): string {
  if (!cues || !cues.length) return '';
  const t = Number(time);
  if (!Number.isFinite(t)) return '';
  let found = '';
  for (const c of cues) {
    if (c.start > t) break;
    if (t < c.end) found = c.text;
  }
  return found;
}

export function pickOverlaySub(
  selected: number | null,
  embedded: Array<{title?: string}>,
  external: MediaSubtitleTrack[],
): MediaSubtitleTrack | null {
  if (selected === null || selected < 0 || !external.length) return null;
  const emb = embedded[selected];
  if (emb && emb.title) {
    const hit = external.find(x => x.title === emb.title || x.name === emb.title);
    if (hit) return hit;
  }
  return external[selected] || null;
}

export function resolveNativeTextIndex(
  selected: number | null,
  embedded: Array<{index: number}>,
  externalCount: number,
): number | null {
  if (selected === null || selected < 0) return null;
  if (embedded.length) {
    const t = embedded[selected];
    return t && typeof t.index === 'number' ? t.index : null;
  }
  return selected < externalCount ? selected : null;
}

export interface PlaybackFailure {
  kind: 'missing' | 'auth' | 'format' | 'decode' | 'network' | 'unknown';
  message: string;
  retryable: boolean;
}

export function classifyPlaybackError(e: any): PlaybackFailure {
  const raw = String((e && e.error && e.error.errorString) || e?.message || e || '未知错误');
  const s = raw.toLowerCase();
  if (/404|not found|不存在|文件不存在/.test(s)) {
    return {kind: 'missing', message: '文件不存在或已被移除', retryable: false};
  }
  if (/401|403|unauthorized|forbidden|token|未授权|登录/.test(s)) {
    return {kind: 'auth', message: '源已失效或登录凭据过期，请重新登录', retryable: true};
  }
  if (/415|unsupported|不支持|格式/.test(s)) {
    return {kind: 'format', message: '当前内核不支持该封装或编码格式', retryable: false};
  }
  if (/decode|解码|codec|mediacodec/.test(s)) {
    return {kind: 'decode', message: '解码失败，可尝试切换软/硬解或更换片源', retryable: true};
  }
  if (/timeout|timed out|network|连接|超时|ioerror|connection/.test(s)) {
    return {kind: 'network', message: '网络连接超时或中断，请重试', retryable: true};
  }
  return {kind: 'unknown', message: '播放失败：' + raw, retryable: true};
}
