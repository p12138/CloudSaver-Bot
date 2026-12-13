// 5 套主题，色值逐一对齐 Web 端 styles.css 的 CSS 变量
export type ThemeName = 'night' | 'day' | 'celadon' | 'indigo' | 'persimmon';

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
  name: 'night', label: '夜场排片', dark: true,
  bg: '#0F1613', bg2: '#131B17', text: '#EDE6D6', textDim: '#C9C2B2', muted: '#7C8B84',
  accent: '#C8452C', accentDeep: '#8C2F1F', gold: '#C9A227', panel: '#101713',
  inputBg: '#0B110E', line: 'rgba(237,230,214,0.14)', danger: '#C8452C', onAccent: '#FBF3E4',
};

const day: Theme = {
  name: 'day', label: '晨间纸页', dark: false,
  bg: '#F6F1E5', bg2: '#EFE9DA', text: '#2E2A24', textDim: '#5A5348', muted: '#8A8272',
  accent: '#C8452C', accentDeep: '#A63520', gold: '#A67C1B', panel: '#FFFDF8',
  inputBg: '#FFFDF8', line: 'rgba(46,42,36,0.18)', danger: '#B33526', onAccent: '#FFF8EE',
};

const celadon: Theme = {
  name: 'celadon', label: '青瓷', dark: false,
  bg: '#EDF1EC', bg2: '#E4EAE3', text: '#25332C', textDim: '#4C5D53', muted: '#7C8B84',
  accent: '#2F7D6D', accentDeep: '#23604F', gold: '#B07C2A', panel: '#FBFDFB',
  inputBg: '#FBFDFB', line: 'rgba(37,51,44,0.17)', danger: '#B03A30', onAccent: '#F2FAF6',
};

const indigo: Theme = {
  name: 'indigo', label: '靛蓝夜航', dark: true,
  bg: '#111624', bg2: '#171E30', text: '#E4E9F5', textDim: '#AAB3C9', muted: '#7E8AA6',
  accent: '#6FA8DC', accentDeep: '#4E7FB0', gold: '#E0B45C', panel: '#141A2A',
  inputBg: '#0A0E1A', line: 'rgba(228,233,245,0.16)', danger: '#E4735C', onAccent: '#0B1020',
};

const persimmon: Theme = {
  name: 'persimmon', label: '柿子暖阳', dark: false,
  bg: '#FBF2E4', bg2: '#F4E9D6', text: '#3A2E22', textDim: '#6B5945', muted: '#9A8871',
  accent: '#D9622B', accentDeep: '#B04E1E', gold: '#B07C2A', panel: '#FFFCF5',
  inputBg: '#FFFCF5', line: 'rgba(58,46,34,0.18)', danger: '#B33526', onAccent: '#FFF6EC',
};

export const THEMES: Record<ThemeName, Theme> = {
  night, day, celadon, indigo, persimmon,
};

export const THEME_ORDER: ThemeName[] = ['night', 'day', 'celadon', 'indigo', 'persimmon'];
