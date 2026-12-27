// gestureLogic.ts —— F01–F05 手势判定纯函数(长按/双击/主轴/亮度音量增量)
import {clampTime} from './skipLogic';
import {clampJumpSeconds} from './preferences';

export const LONG_PRESS_MS = 450;
export const DOUBLE_TAP_MS = 280;
export const MOVE_THRESHOLD = 10;
export const BRIGHTNESS_MIN = 0.15;
export const BRIGHTNESS_MAX = 1;
export const VOLUME_MIN = 0;
export const VOLUME_MAX = 1;
export const VERTICAL_SWIPE_RANGE = 180;

export type TapZone = 'left' | 'center' | 'right';
export type GestureAxis = 'horizontal' | 'vertical';
export type SwipeSide = 'brightness' | 'volume';

// 舞台宽度 1/3、2/3 分区: <1/3 左侧, >2/3 右侧, 其余中央
export function classifyTapZone(x: number, stageWidth: number): TapZone {
  if (!Number.isFinite(x) || !Number.isFinite(stageWidth) || stageWidth <= 0) {
    return 'center';
  }
  const ratio = x / stageWidth;
  if (ratio < 1 / 3) {
    return 'left';
  }
  if (ratio > 2 / 3) {
    return 'right';
  }
  return 'center';
}

// 280ms 内两次点击判定为双击(与原型一致: 严格小于 280ms)
export function isDoubleTap(lastTapAt: number, now: number, windowMs = DOUBLE_TAP_MS): boolean {
  return lastTapAt > 0 && now >= lastTapAt && now - lastTapAt < windowMs;
}

// 位移超过阈值后按主轴分类; 未超过返回 null(仍视为按下未移动)
export function classifyAxis(dx: number, dy: number, threshold = MOVE_THRESHOLD): GestureAxis | null {
  if (!Number.isFinite(dx) || !Number.isFinite(dy)) {
    return null;
  }
  if (Math.abs(dx) <= threshold && Math.abs(dy) <= threshold) {
    return null;
  }
  return Math.abs(dy) > Math.abs(dx) ? 'vertical' : 'horizontal';
}

// 纵向滑动: 起点在左半屏调亮度, 右半屏调音量
export function swipeSideFor(startX: number, stageWidth: number): SwipeSide {
  if (!Number.isFinite(stageWidth) || stageWidth <= 0) {
    return 'brightness';
  }
  return startX < stageWidth / 2 ? 'brightness' : 'volume';
}

export function isLongPressReady(elapsedMs: number, moved: boolean): boolean {
  return !moved && elapsedMs >= LONG_PRESS_MS;
}

export function applyBrightnessDelta(
  current: number,
  dy: number,
  range = VERTICAL_SWIPE_RANGE,
): number {
  const base = Number.isFinite(current) ? current : BRIGHTNESS_MAX;
  const delta = Number.isFinite(dy) && range > 0 ? -dy / range : 0;
  return Math.min(BRIGHTNESS_MAX, Math.max(BRIGHTNESS_MIN, base + delta));
}

export function applyVolumeDelta(
  current: number,
  dy: number,
  range = VERTICAL_SWIPE_RANGE,
): number {
  const base = Number.isFinite(current) ? current : 0.7;
  const delta = Number.isFinite(dy) && range > 0 ? -dy / range : 0;
  return Math.min(VOLUME_MAX, Math.max(VOLUME_MIN, base + delta));
}

export type DoubleTapAction =
  | {type: 'togglePlay'}
  | {type: 'seek'; target: number; label: string};

export function doubleTapAction(
  zone: TapZone,
  currentTime: number,
  duration: number,
  jumpSeconds: number,
): DoubleTapAction {
  if (zone === 'center') {
    return {type: 'togglePlay'};
  }
  const jump = clampJumpSeconds(jumpSeconds);
  const cur = Number.isFinite(currentTime) ? currentTime : 0;
  const target =
    zone === 'left' ? clampTime(cur - jump, duration) : clampTime(cur + jump, duration);
  return {
    type: 'seek',
    target,
    label: (zone === 'left' ? '-' : '+') + jump + 's',
  };
}

// 统一 seek 后等待播放器收敛: 期间丢弃明显来自旧位置的 onProgress, 避免时间回跳。
export function shouldAcceptProgress(
  currentTime: number,
  pendingTarget: number | null,
  pendingAt: number,
  now: number,
  settleMs = 900,
  tolerance = 1.5,
): boolean {
  if (pendingTarget == null) {
    return true;
  }
  if (!Number.isFinite(currentTime)) {
    return false;
  }
  if (now - pendingAt >= settleMs) {
    return true;
  }
  return Math.abs(currentTime - pendingTarget) <= tolerance;
}
