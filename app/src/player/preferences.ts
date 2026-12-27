// preferences.ts —— F02/F03/F07/F08 播放器偏好默认值、clamp 与持久化规范化(纯函数)
export type ResumePolicy = 'ask' | 'resume' | 'replay';
export type TimeMode = 'cur' | 'rem';

export interface PlayerPrefs {
  jumpSeconds: number; // F02 双击快进/快退间隔, 1..60, 默认 10
  holdRate: number; // F03 长按临时倍速, 2..8, 默认 3
  rememberRate: boolean; // F03 记住倍速
  savedRate: number; // F03 已选倍速(记住开关打开时下次载入生效)
  resumePolicy: ResumePolicy; // F07 续播策略, 默认 ask
  autoPip: boolean; // F08 退后台自动 PiP
}

export const JUMP_MIN = 1;
export const JUMP_MAX = 60;
export const HOLD_RATE_MIN = 2;
export const HOLD_RATE_MAX = 8;
export const RATE_MIN = 0.25;
export const RATE_MAX = 4;
export const SPEED_OPTIONS = [0.5, 0.75, 1, 1.25, 1.5, 2, 3];

export const DEFAULT_PLAYER_PREFS: PlayerPrefs = {
  jumpSeconds: 10,
  holdRate: 3,
  rememberRate: false,
  savedRate: 1,
  resumePolicy: 'ask',
  autoPip: false,
};

function finiteOr(value: any, fallback: number): number {
  const n = Number(value);
  return Number.isFinite(n) ? n : fallback;
}

export function clampJumpSeconds(value: number): number {
  const n = Math.round(finiteOr(value, DEFAULT_PLAYER_PREFS.jumpSeconds));
  return Math.min(JUMP_MAX, Math.max(JUMP_MIN, n));
}

export function clampHoldRate(value: number): number {
  const n = Math.round(finiteOr(value, DEFAULT_PLAYER_PREFS.holdRate));
  return Math.min(HOLD_RATE_MAX, Math.max(HOLD_RATE_MIN, n));
}

export function clampRate(value: number): number {
  const n = finiteOr(value, 1);
  const clamped = Math.min(RATE_MAX, Math.max(RATE_MIN, n));
  return Math.round(clamped * 100) / 100;
}

export function normalizeResumePolicy(value: any): ResumePolicy {
  return value === 'resume' || value === 'replay' ? value : 'ask';
}

export function normalizePrefs(raw: any): PlayerPrefs {
  const o = raw && typeof raw === 'object' ? raw : {};
  return {
    jumpSeconds: clampJumpSeconds(o.jumpSeconds),
    holdRate: clampHoldRate(o.holdRate),
    rememberRate: o.rememberRate === true,
    savedRate: clampRate(o.savedRate),
    resumePolicy: normalizeResumePolicy(o.resumePolicy),
    autoPip: o.autoPip === true,
  };
}

// 当前生效的常规倍速: 长按临时倍速优先; 否则按「记住倍速」决定是否沿用已选倍速。
export function effectiveRate(prefs: PlayerPrefs, holdActive: boolean): number {
  if (holdActive) {
    return clampHoldRate(prefs.holdRate);
  }
  return prefs.rememberRate ? clampRate(prefs.savedRate) : 1;
}

export function formatRate(rate: number): string {
  const r = finiteOr(rate, 1);
  const text = Number.isInteger(r) ? r.toFixed(1) : String(Math.round(r * 100) / 100);
  return text + 'x';
}
