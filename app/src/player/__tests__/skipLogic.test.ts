// skipLogic 单测 —— F06 跳过片头片尾
import {describe, expect, test} from '@jest/globals';
import {autoSkipTarget, clampTime, DEFAULT_SKIP_CONFIG, hasIntro, hasOutro, inIntro, inOutro, SkipConfig} from '../skipLogic';

const cfg: SkipConfig = {introEnd: 90, outroStart: 165, autoSkip: true};
const DUR = 180;

describe('F06 skipLogic', () => {
  test('hasIntro / hasOutro 未设置判断', () => {
    expect(hasIntro({introEnd: 0, outroStart: 0, autoSkip: true})).toBe(false);
    expect(hasIntro(cfg)).toBe(true);
    expect(hasOutro(cfg, DUR)).toBe(true);
    expect(hasOutro({introEnd: 90, outroStart: 0, autoSkip: true}, DUR)).toBe(false);
    // outroStart >= duration 视为未设置
    expect(hasOutro({introEnd: 90, outroStart: 180, autoSkip: true}, 180)).toBe(false);
    expect(hasOutro({introEnd: 90, outroStart: 200, autoSkip: true}, 180)).toBe(false);
    expect(hasOutro(cfg, 0)).toBe(false);
  });

  test('inIntro 边界: [0, introEnd)', () => {
    expect(inIntro(0, cfg)).toBe(true);
    expect(inIntro(89.9, cfg)).toBe(true);
    expect(inIntro(90, cfg)).toBe(false); // 边界: introEnd 处不算片头
    expect(inIntro(100, cfg)).toBe(false);
    expect(inIntro(-1, cfg)).toBe(false);
    expect(inIntro(30, {introEnd: 0, outroStart: 0, autoSkip: true})).toBe(false);
  });

  test('inOutro 边界: (outroStart, duration]', () => {
    expect(inOutro(165, cfg, DUR)).toBe(false); // 边界: outroStart 处不算片尾
    expect(inOutro(165.1, cfg, DUR)).toBe(true);
    expect(inOutro(180, cfg, DUR)).toBe(true);
    expect(inOutro(160, cfg, DUR)).toBe(false);
  });

  test('autoSkipTarget: 片头 / 片尾 / 关闭', () => {
    expect(autoSkipTarget(30, cfg, DUR)).toBe(90);
    expect(autoSkipTarget(170, cfg, DUR)).toBe(180);
    expect(autoSkipTarget(120, cfg, DUR)).toBe(null); // 区间外不跳
    expect(autoSkipTarget(30, {introEnd: 90, outroStart: 165, autoSkip: false}, DUR)).toBe(null);
  });

  test('autoSkipTarget: 同时命中时片尾优先', () => {
    const both: SkipConfig = {introEnd: 170, outroStart: 165, autoSkip: true};
    expect(autoSkipTarget(168, both, DUR)).toBe(180);
  });

  test('autoSkipTarget 在边界点不触发(防重复 OSD)', () => {
    expect(autoSkipTarget(90, cfg, DUR)).toBe(null); // 已在片头结束点
    const target = autoSkipTarget(180, cfg, DUR);
    expect(target).toBe(180);
    expect(target! > 180 + 1e-6).toBe(false); // 播放器侧用 target>next 防重复
  });

  test('clampTime', () => {
    expect(clampTime(-5, 100)).toBe(0);
    expect(clampTime(150, 100)).toBe(100);
    expect(clampTime(50, 100)).toBe(50);
    expect(clampTime(NaN, 100)).toBe(0);
  });

  test('DEFAULT_SKIP_CONFIG', () => {
    expect(DEFAULT_SKIP_CONFIG).toEqual({introEnd: 0, outroStart: 0, autoSkip: true});
  });
});
