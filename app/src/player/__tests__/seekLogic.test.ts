// seekLogic 单测 —— 统一 seek clamp 与 F06 自动跳过去重
import {describe, expect, test} from '@jest/globals';
import {planAutoSkip, resolveSeekTarget} from '../seekLogic';

const cfg = {introEnd: 90, outroStart: 165, autoSkip: true};
const DUR = 180;

describe('seekLogic', () => {
  test('resolveSeekTarget clamp 到 [0, duration]', () => {
    expect(resolveSeekTarget(50, 180)).toBe(50);
    expect(resolveSeekTarget(-20, 180)).toBe(0);
    expect(resolveSeekTarget(999, 180)).toBe(180);
    expect(resolveSeekTarget(50, 0)).toBe(0);
  });

  test('planAutoSkip 片头/片尾与关闭开关', () => {
    expect(planAutoSkip(30, cfg, DUR, null, 1000)).toEqual({target: 90, label: '已自动跳过片头'});
    expect(planAutoSkip(170, cfg, DUR, null, 1000)).toEqual({target: 180, label: '已自动跳过片尾'});
    expect(planAutoSkip(120, cfg, DUR, null, 1000)).toBe(null);
    expect(planAutoSkip(30, {...cfg, autoSkip: false}, DUR, null, 1000)).toBe(null);
  });

  test('planAutoSkip 冷却期内同目标去重, 防止重复 OSD / seek', () => {
    const last = {target: 90, at: 1000};
    expect(planAutoSkip(30, cfg, DUR, last, 1500)).toBe(null);
    expect(planAutoSkip(30, cfg, DUR, last, 2200)).toEqual({target: 90, label: '已自动跳过片头'});
    // 不同目标不互相抑制
    expect(planAutoSkip(170, cfg, DUR, last, 1500)).toEqual({target: 180, label: '已自动跳过片尾'});
  });

  test('planAutoSkip 边界不重复触发', () => {
    expect(planAutoSkip(90, cfg, DUR, null, 1000)).toBe(null);
    expect(planAutoSkip(180, cfg, DUR, null, 1000)).toBe(null);
  });
});
