// resumeLogic.ts —— F07 续播策略与按 URI 持久化进度(纯函数)
import {clampTime} from './skipLogic';
import {ResumePolicy} from './preferences';

export const RESUME_MIN_SECONDS = 5;
export const RESUME_NEAR_END_SECONDS = 5;

export interface ResumeDecision {
  action: 'none' | 'resume' | 'replay' | 'ask';
  time: number;
}

export function isResumableProgress(saved: number, duration = 0): boolean {
  if (!Number.isFinite(saved) || saved < RESUME_MIN_SECONDS) {
    return false;
  }
  if (duration > 0 && saved >= duration - RESUME_NEAR_END_SECONDS) {
    return false;
  }
  return true;
}

export function decideResume(
  policy: ResumePolicy,
  saved: number,
  duration = 0,
): ResumeDecision {
  if (!isResumableProgress(saved, duration)) {
    return {action: 'none', time: 0};
  }
  if (policy === 'resume') {
    return {action: 'resume', time: saved};
  }
  if (policy === 'replay') {
    return {action: 'replay', time: 0};
  }
  return {action: 'ask', time: saved};
}

// onLoad 拿到真实时长后决定最终起始点; 临近结尾视为看完, 从头开始。
export function resolveStartAt(saved: number, duration: number): number {
  if (!Number.isFinite(saved) || saved <= 0) {
    return 0;
  }
  if (duration > 0 && saved >= duration - RESUME_NEAR_END_SECONDS) {
    return 0;
  }
  if (duration > 0) {
    return clampTime(saved, duration);
  }
  return saved;
}

export function clampProgress(seconds: number): number {
  return Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0;
}

export function progressKey(uri: string): string {
  return '@cloudsaver/player/progress/v1/' + encodeURIComponent(String(uri || ''));
}
