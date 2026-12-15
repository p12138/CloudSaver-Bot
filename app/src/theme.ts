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
  bg: '#000000', bg2: '#121212', text: '#FFFFFF', textDim: '#CCCCCC', muted: '#999999',
  accent: '#BFBFBF', accentDeep: '#8A8A8A', gold: '#B8B8B8', panel: 'rgba(24,24,24,0.85)',
  inputBg: 'rgba(0,0,0,0.30)', line: 'rgba(255,255,255,0.10)', danger: '#D96056', onAccent: '#000000',
  glassBorder: 'rgba(200,200,200,0.24)', hi: 'rgba(255,255,255,0.12)',
  glow: 'rgba(180,180,180,0.22)', overlay: 'rgba(180,180,180,0.08)',
  ok: '#6FB994', ghost: 'rgba(255,255,255,0.04)',
};

const day: Theme = {
  name: 'day', label: '浅色', dark: false,
  // 纯净白毛玻璃底：纯白背景 + 真 BlurView 导航模糊 + 半透明白面板 + 细亮边，无任何彩色光斑。
  bg: '#FFFFFF', bg2: '#F7F7F7', text: '#000000', textDim: '#333333', muted: '#666666',
  accent: '#3A3A3A', accentDeep: '#2A2A2A', gold: '#3A3A3A', panel: 'rgba(255,255,255,0.75)',
  inputBg: 'rgba(0,0,0,0.06)', line: 'rgba(0,0,0,0.14)', danger: '#B4483F', onAccent: '#FFFFFF',
  glassBorder: 'rgba(255,255,255,0.90)', hi: 'rgba(255,255,255,0.60)',
  glow: 'rgba(0,0,0,0.10)', overlay: 'rgba(0,0,0,0.035)',
  ok: '#4A8C6B', ghost: 'rgba(0,0,0,0.07)',
};

export const THEMES: Record<ThemeName, Theme> = { day, night };

/** 设置页展示顺序：白天 / 黑夜 / 跟随系统 */
export const THEME_ORDER: ThemeChoice[] = ['day', 'night', 'system'];

export const THEME_LABELS: Record<ThemeChoice, string> = {
  day: '浅色',
  night: '深色',
  system: '跟随系统',
};
