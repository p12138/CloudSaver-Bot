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
  bg: '#100E0B', bg2: '#191510', text: '#F0EBE3', textDim: '#D0C8BC', muted: '#9A9083',
  accent: '#B9B0A3', accentDeep: '#8A8175', gold: '#E0A85C', panel: 'rgba(30,26,21,0.85)',
  inputBg: 'rgba(0,0,0,0.30)', line: 'rgba(255,255,255,0.10)', danger: '#D96056', onAccent: '#16120E',
  glassBorder: 'rgba(185,176,163,0.24)', hi: 'rgba(255,255,255,0.12)',
  glow: 'rgba(224,168,92,0.22)', overlay: 'rgba(224,168,92,0.08)',
  ok: '#6FB994', ghost: 'rgba(255,255,255,0.04)',
};

const day: Theme = {
  name: 'day', label: '浅色', dark: false,
  // 纯净白毛玻璃底：纯白背景 + 真 BlurView 导航模糊 + 半透明白面板 + 细亮边，无任何彩色光斑。
  bg: '#FFFFFF', bg2: '#F7F7F7', text: '#2B2723', textDim: '#4A443C', muted: '#6B645A',
  accent: '#5C554C', accentDeep: '#413B34', gold: '#B4762F', panel: 'rgba(255,255,255,0.75)',
  inputBg: 'rgba(43,39,35,0.06)', line: 'rgba(43,39,35,0.14)', danger: '#B4483F', onAccent: '#FFFFFF',
  glassBorder: 'rgba(255,255,255,0.90)', hi: 'rgba(255,255,255,0.60)',
  glow: 'rgba(43,39,35,0.10)', overlay: 'rgba(43,39,35,0.035)',
  ok: '#4A8C6B', ghost: 'rgba(43,39,35,0.07)',
};

export const THEMES: Record<ThemeName, Theme> = { day, night };

/** 设置页展示顺序：白天 / 黑夜 / 跟随系统 */
export const THEME_ORDER: ThemeChoice[] = ['day', 'night', 'system'];

export const THEME_LABELS: Record<ThemeChoice, string> = {
  day: '浅色',
  night: '深色',
  system: '跟随系统',
};
