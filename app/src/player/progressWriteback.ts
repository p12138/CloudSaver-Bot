// progressWriteback.ts —— P3 进度回写与跨端进度合并纯逻辑
import type {MediaProgressRecord, MediaStateResult} from '../api';
import {normalizeStatePath} from './skipScope';

export const PROGRESS_THROTTLE_MS = 2000;
export const NEAR_END_SECONDS = 5;

export function shouldWriteProgress(
  now: number, lastAt: number, time: number, duration: number,
  throttleMs = PROGRESS_THROTTLE_MS,
): boolean {
  if (!Number.isFinite(time) || time < 1) return false;
  if (duration > 0 && time >= duration - NEAR_END_SECONDS) return false;
  return now - lastAt >= throttleMs;
}

export function progressPercent(time: number, duration: number): number {
  if (!Number.isFinite(time) || !Number.isFinite(duration) || duration <= 0 || time <= 0) return 0;
  return Math.max(0, Math.min(100, Math.round((time / duration) * 100)));
}

export function resolveProgress(
  localTime: number, remote?: MediaProgressRecord | null,
): number {
  const lt = Number(localTime) || 0;
  const rt = Number(remote && remote.time) || 0;
  return Math.max(lt, rt);
}

export function progressForPath(
  state: MediaStateResult | null, path: string,
): MediaProgressRecord | null {
  if (!state || !state.progress) return null;
  const key = normalizeStatePath(path);
  if (state.progress[key]) return state.progress[key];
  const hit = Object.keys(state.progress).find(k => normalizeStatePath(k) === key);
  return hit ? state.progress[hit] : null;
}

/** 继续观看有效进度：后端 media_state 可用时以它为唯一权威（含清空），
 *  仅当后端状态不可用时回退本地 AsyncStorage。 */
export function effectiveItemProgress(
  files: Array<{path?: string; url?: string}> | undefined,
  remoteState: MediaStateResult | null,
  localProgress: {[uri: string]: number} | null,
  backendProgress = 0,
): number {
  const list = files || [];
  if (remoteState && remoteState.progress) {
    let best = 0;
    for (const f of list) {
      const rec = progressForPath(remoteState, f.url || f.path || '')
        || progressForPath(remoteState, f.path || f.url || '');
      if (rec) best = Math.max(best, resolveProgress(0, rec));
    }
    return best;
  }
  let best = Math.max(0, Number(backendProgress) || 0);
  const local = localProgress || {};
  for (const f of list) {
    best = Math.max(best, Number(local[f.path || ''] || local[f.url || '']) || 0);
  }
  return best;
}
