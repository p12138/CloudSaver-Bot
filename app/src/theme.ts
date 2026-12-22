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
  bg: '#07131D', bg2: '#0B1B26',
  text: '#EEFBFF', textDim: '#B9D2DF', muted: '#8EA9B9',
  accent: '#6FE7D2', accentDeep: '#3DBEAD', gold: '#F4C878',
  panel: 'rgba(20,52,68,0.58)', inputBg: 'rgba(3,14,22,0.42)',
  line: 'rgba(161,226,255,0.26)', danger: '#FF7B73', onAccent: '#04141C',
  glassBorder: 'rgba(161,226,255,0.32)',
  hi: 'rgba(255,255,255,0.14)',
  glow: 'rgba(111,231,210,0.24)',
  overlay: 'rgba(111,231,210,0.09)',
  ok: '#66DFA5', ghost: 'rgba(255,255,255,0.06)',
};

const day: Theme = {
  name: 'day', label: '浅色', dark: false,
  // 方向一：极光玻璃舱——浅冷底、通透白玻璃、青蓝强调。
  bg: '#EAF4FF', bg2: '#F3F9FF',
  text: '#10243A', textDim: '#3D5872', muted: '#647B92',
  accent: '#1D7CFF', accentDeep: '#1264D8', gold: '#C68A2E',
  panel: 'rgba(255,255,255,0.62)', inputBg: 'rgba(255,255,255,0.66)',
  line: 'rgba(255,255,255,0.86)', danger: '#D84A55', onAccent: '#FFFFFF',
  glassBorder: 'rgba(255,255,255,0.92)',
  hi: 'rgba(255,255,255,0.78)',
  glow: 'rgba(29,124,255,0.18)',
  overlay: 'rgba(29,124,255,0.07)',
  ok: '#12A87A', ghost: 'rgba(29,124,255,0.07)',
};

export const THEMES: Record<ThemeName, Theme> = { day, night };

/** 设置页展示顺序：白天 / 黑夜 / 跟随系统 */
export const THEME_ORDER: ThemeChoice[] = ['day', 'night', 'system'];

export const THEME_LABELS: Record<ThemeChoice, string> = {
  day: '浅色',
  night: '深色',
  system: '跟随系统',
};
