// 主题系统：仅保留浅色 / 深色两套色值 + 跟随系统（解析为其中一套）
// 配色与 Web UI「深海调度台 Abyssal Console」对齐：磷光青=科技 / 琥珀=生活温度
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
  // 深海调度台视觉扩展（均有默认值，旧字段零破坏）
  glassBorder: string;  // 玻璃卡片亮边框
  hi: string;           // 内高光（inset highlight）
  glow: string;         // 发光阴影色
  overlay: string;      // 光斑/遮罩
  ok: string;           // 成功绿
  ghost: string;        // 次级按钮底
}

const night: Theme = {
  name: 'night', label: '深色', dark: true,
  bg: '#060B11', bg2: '#0B141C', text: '#EAF4F6', textDim: '#C6D8DF', muted: '#7E97A6',
  accent: '#4FD1C5', accentDeep: '#2E9C93', gold: '#F6AD55', panel: 'rgba(20,34,45,0.92)',
  inputBg: 'rgba(0,0,0,0.26)', line: 'rgba(255,255,255,0.12)', danger: '#E5655B', onAccent: '#08131A',
  glassBorder: 'rgba(120,230,215,0.26)', hi: 'rgba(255,255,255,0.16)',
  glow: 'rgba(79,209,197,0.30)', overlay: 'rgba(79,209,197,0.10)',
  ok: '#5FD09B', ghost: 'rgba(255,255,255,0.04)',
};

const day: Theme = {
  name: 'day', label: '浅色', dark: false,
  // 冷青灰底：按钮/标签透明后透出的是有色底，不再是"白条"。非纯白 #FFFFFF。
  bg: '#DCE7EB', bg2: '#D2E0E5', text: '#16202B', textDim: '#3A4A5B', muted: '#556775',
  accent: '#0E9C8F', accentDeep: '#0A7A70', gold: '#C9741F', panel: '#E9F2F4',
  inputBg: 'rgba(16,48,60,0.07)', line: 'rgba(14,80,88,0.18)', danger: '#C8453C', onAccent: '#FFFFFF',
  glassBorder: 'rgba(14,156,143,0.28)', hi: 'rgba(255,255,255,0.55)',
  glow: 'rgba(14,156,143,0.32)', overlay: 'rgba(16,48,60,0.10)',
  ok: '#1E9C6B', ghost: 'rgba(16,48,60,0.08)',
};

export const THEMES: Record<ThemeName, Theme> = { day, night };

/** 设置页展示顺序：白天 / 黑夜 / 跟随系统 */
export const THEME_ORDER: ThemeChoice[] = ['day', 'night', 'system'];

export const THEME_LABELS: Record<ThemeChoice, string> = {
  day: '浅色',
  night: '深色',
  system: '跟随系统',
};
