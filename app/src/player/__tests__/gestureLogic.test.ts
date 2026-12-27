// gestureLogic 单测 —— F01–F05 手势判定与增量 clamp
import {describe, expect, test} from '@jest/globals';
import {
  applyBrightnessDelta,
  applyVolumeDelta,
  classifyAxis,
  classifyTapZone,
  DOUBLE_TAP_MS,
  doubleTapAction,
  isDoubleTap,
  isLongPressReady,
  LONG_PRESS_MS,
  MOVE_THRESHOLD,
  shouldAcceptProgress,
  swipeSideFor,
} from '../gestureLogic';

describe('F01–F05 gestureLogic', () => {
  test('classifyTapZone 按舞台 1/3、2/3 分区', () => {
    expect(classifyTapZone(0, 300)).toBe('left');
    expect(classifyTapZone(99, 300)).toBe('left');
    expect(classifyTapZone(100, 300)).toBe('center');
    expect(classifyTapZone(150, 300)).toBe('center');
    expect(classifyTapZone(200, 300)).toBe('center');
    expect(classifyTapZone(201, 300)).toBe('right');
    expect(classifyTapZone(299, 300)).toBe('right');
    expect(classifyTapZone(10, 0)).toBe('center');
  });

  test('isDoubleTap 280ms 窗口', () => {
    expect(DOUBLE_TAP_MS).toBe(280);
    expect(isDoubleTap(1000, 1100)).toBe(true);
    expect(isDoubleTap(1000, 1279)).toBe(true);
    expect(isDoubleTap(1000, 1280)).toBe(false);
    expect(isDoubleTap(0, 100)).toBe(false);
    expect(isDoubleTap(1000, 999)).toBe(false);
  });

  test('classifyAxis 阈值与主轴', () => {
    expect(MOVE_THRESHOLD).toBe(10);
    expect(classifyAxis(5, 5)).toBe(null);
    expect(classifyAxis(10, 10)).toBe(null);
    expect(classifyAxis(11, 2)).toBe('horizontal');
    expect(classifyAxis(2, 11)).toBe('vertical');
    expect(classifyAxis(-30, 12)).toBe('horizontal');
    expect(classifyAxis(8, -40)).toBe('vertical');
    expect(classifyAxis(NaN, 30)).toBe(null);
  });

  test('swipeSideFor 左半屏亮度 / 右半屏音量', () => {
    expect(swipeSideFor(0, 300)).toBe('brightness');
    expect(swipeSideFor(149, 300)).toBe('brightness');
    expect(swipeSideFor(150, 300)).toBe('volume');
    expect(swipeSideFor(299, 300)).toBe('volume');
    expect(swipeSideFor(10, 0)).toBe('brightness');
  });

  test('isLongPressReady 450ms 且无位移', () => {
    expect(LONG_PRESS_MS).toBe(450);
    expect(isLongPressReady(449, false)).toBe(false);
    expect(isLongPressReady(450, false)).toBe(true);
    expect(isLongPressReady(500, true)).toBe(false);
  });

  test('applyBrightnessDelta / applyVolumeDelta 方向与 clamp', () => {
    expect(applyBrightnessDelta(0.5, -45)).toBeCloseTo(0.75, 5); // 上滑变亮
    expect(applyBrightnessDelta(0.5, 45)).toBeCloseTo(0.25, 5);
    expect(applyBrightnessDelta(0.2, 90)).toBe(0.15);
    expect(applyBrightnessDelta(0.95, -90)).toBe(1);
    expect(applyVolumeDelta(0.5, -45)).toBeCloseTo(0.75, 5);
    expect(applyVolumeDelta(0.5, 45)).toBeCloseTo(0.25, 5);
    expect(applyVolumeDelta(0.1, 90)).toBe(0);
    expect(applyVolumeDelta(0.9, -90)).toBe(1);
  });

  test('doubleTapAction 中央切换播放 / 两侧 ∓N 秒并 clamp', () => {
    expect(doubleTapAction('center', 40, 180, 10)).toEqual({type: 'togglePlay'});
    expect(doubleTapAction('left', 40, 180, 10)).toEqual({type: 'seek', target: 30, label: '-10s'});
    expect(doubleTapAction('right', 40, 180, 10)).toEqual({type: 'seek', target: 50, label: '+10s'});
    expect(doubleTapAction('left', 3, 180, 10)).toEqual({type: 'seek', target: 0, label: '-10s'});
    expect(doubleTapAction('right', 175, 180, 10)).toEqual({type: 'seek', target: 180, label: '+10s'});
    // 间隔越界按 1..60 clamp
    expect(doubleTapAction('right', 10, 180, 999)).toEqual({type: 'seek', target: 70, label: '+60s'});
  });

  test('shouldAcceptProgress 统一 seek 收敛窗口内丢弃旧进度', () => {
    expect(shouldAcceptProgress(30, null, 0, 1000)).toBe(true);
    expect(shouldAcceptProgress(5, 90, 1000, 1100)).toBe(false); // 旧位置 5s 被忽略
    expect(shouldAcceptProgress(90.4, 90, 1000, 1100)).toBe(true);
    expect(shouldAcceptProgress(5, 90, 1000, 2000)).toBe(true); // 超过收敛窗口不再拦截
    expect(shouldAcceptProgress(NaN, 90, 1000, 1100)).toBe(false);
  });
});
