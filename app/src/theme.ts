// 主题系统：仅保留白天 / 黑夜两套色值 + 跟随系统（解析为其中一套）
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
  accent: string;   // vermilion
  accentDeep: string;
  gold: string;
  panel: string;
  inputBg: string;
  line: string;
  danger: string;
  onAccent: string;
}

const night: Theme = {
  name: 'night', label: '深色', dark: true,
  bg: '#0F1613', bg2: '#131B17', text: '#EDE6D6', textDim: '#C9C2B2', muted: '#7C8B84',
  accent: '#C8452C', accentDeep: '#8C2F1F', gold: '#C9A227', panel: '#101713',
  inputBg: '#0B110E', line: 'rgba(237,230,214,0.14)', danger: '#C8452C', onAccent: '#FBF3E4',
};

const day: Theme = {
  name: 'day', label: '浅色', dark: false,
  bg: '#F6F1E5', bg2: '#EFE9DA', text: '#2E2A24', textDim: '#5A5348', muted: '#8A8272',
  accent: '#C8452C', accentDeep: '#A63520', gold: '#A67C1B', panel: '#FFFDF8',
  inputBg: '#FFFDF8', line: 'rgba(46,42,36,0.18)', danger: '#B33526', onAccent: '#FFF8EE',
};

export const THEMES: Record<ThemeName, Theme> = { day, night };

/** 设置页展示顺序：白天 / 黑夜 / 跟随系统 */
export const THEME_ORDER: ThemeChoice[] = ['day', 'night', 'system'];

export const THEME_LABELS: Record<ThemeChoice, string> = {
  day: '浅色',
  night: '深色',
  system: '跟随系统',
};
