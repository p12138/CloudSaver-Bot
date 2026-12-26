// 主题系统：仅保留浅色 / 深色两套色值 + 跟随系统（解析为其中一套）
// UI 方向一「极光玻璃舱」：浅冷极光玻璃 + 磷光青强调；深色为同一体系的夜间冷玻璃。
export type ThemeName = 'day' | 'night';
export type ThemeChoice = ThemeName | 'system';

export interface Theme {
  name: ThemeName;
  label: string;
  dark: boolean;
  bg: string;
  bg2: string;
  text: string;
  textDim: string;
  muted: string;
  accent: string;
  accentDeep: string;
  gold: string;
  panel: string;
  inputBg: string;
  line: string;
  danger: string;
  onAccent: string;
  // 玻璃视觉扩展
  glassBorder: string;
  hi: string;
  glow: string;
  overlay: string;
  ok: string;
  ghost: string;
}

const night: Theme = {
  name: 'night', label: '深色', dark: true,
  bg: '#08121E', bg2: '#0D1B29',
  text: '#EEFBFF', textDim: '#B9D2DF', muted: '#8EA9B9',
  accent: '#FF9F4A', accentDeep: '#F07F2B', gold: '#F4C878',
  panel: 'rgba(26,44,62,0.74)', inputBg: 'rgba(8,18,30,0.55)',
  line: 'rgba(255,190,140,0.24)', danger: '#FF7B73', onAccent: '#06121C',
  glassBorder: 'rgba(255,214,176,0.30)',
  hi: 'rgba(255,255,255,0.16)',
  glow: 'rgba(255,151,70,0.26)',
  overlay: 'rgba(255,151,70,0.13)',
  ok: '#66DFA5', ghost: 'rgba(255,170,100,0.08)',
};

const day: Theme = {
  name: 'day', label: '浅色', dark: false,
  // 暖橙玻璃：浅冷底略加深、白玻璃卡更亮、暖橙强调（2026-12-25 去蓝改橙+拉开层次）。
  bg: '#DEE9F5', bg2: '#ECF3FB',
  text: '#10243A', textDim: '#3D5872', muted: '#647B92',
  accent: '#D95F08', accentDeep: '#B24A07', gold: '#C68A2E',
  panel: 'rgba(255,255,255,0.84)', inputBg: 'rgba(255,255,255,0.90)',
  line: 'rgba(255,255,255,0.94)', danger: '#D84A55', onAccent: '#FFFFFF',
  glassBorder: 'rgba(255,255,255,0.98)',
  hi: 'rgba(255,255,255,0.86)',
  glow: 'rgba(232,106,12,0.20)',
  overlay: 'rgba(232,106,12,0.10)',
  ok: '#12A87A', ghost: 'rgba(232,106,12,0.08)',
};

export const THEMES: Record<ThemeName, Theme> = { day, night };

/** 设置页展示顺序：白天 / 黑夜 / 跟随系统 */
export const THEME_ORDER: ThemeChoice[] = ['day', 'night', 'system'];

export const THEME_LABELS: Record<ThemeChoice, string> = {
  day: '浅色',
  night: '深色',
  system: '跟随系统',
};
