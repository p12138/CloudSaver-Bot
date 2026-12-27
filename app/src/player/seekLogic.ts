// seekLogic.ts —— 统一 seek 目标 clamp 与 F06 自动跳过去重(避免重复 OSD / 时间回跳)
import {autoSkipTarget, clampTime, SkipConfig} from './skipLogic';

export type SeekSource =
  | 'bar'
  | 'mini'
  | 'drag'
  | 'doubletap'
  | 'skip'
  | 'auto'
  | 'resume'
  | 'control';

export interface AutoSkipMark {
  target: number;
  at: number;
}

export interface AutoSkipPlan {
  target: number;
  label: string;
}

export function resolveSeekTarget(requested: number, duration: number): number {
  const safeDur = duration > 0 ? duration : 0;
  return clampTime(requested, safeDur);
}

export function planAutoSkip(
  time: number,
  cfg: SkipConfig,
  duration: number,
  lastAuto: AutoSkipMark | null,
  now: number,
  cooldownMs = 1200,
): AutoSkipPlan | null {
  const target = autoSkipTarget(time, cfg, duration);
  if (target == null || !(target > time + 1e-6)) {
    return null;
  }
  if (
    lastAuto &&
    Math.abs(target - lastAuto.target) < 0.5 &&
    now - lastAuto.at >= 0 &&
    now - lastAuto.at < cooldownMs
  ) {
    return null;
  }
  return {
    target,
    label: target >= duration ? '已自动跳过片尾' : '已自动跳过片头',
  };
}
