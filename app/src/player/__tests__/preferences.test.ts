// preferences 单测 —— F02/F03/F07/F08 偏好默认值、clamp 与持久化规范化
import {describe, expect, test} from '@jest/globals';
import {
  clampHoldRate,
  clampJumpSeconds,
  clampRate,
  DEFAULT_PLAYER_PREFS,
  effectiveRate,
  formatRate,
  normalizePrefs,
  normalizeResumePolicy,
} from '../preferences';

describe('player preferences', () => {
  test('默认值: 10s / 3x / Ask / 不记住倍速 / 自动 PiP 关', () => {
    expect(DEFAULT_PLAYER_PREFS).toEqual({
      jumpSeconds: 10,
      holdRate: 3,
      rememberRate: false,
      savedRate: 1,
      resumePolicy: 'ask',
      autoPip: false,
    });
  });

  test('clampJumpSeconds 1..60', () => {
    expect(clampJumpSeconds(10)).toBe(10);
    expect(clampJumpSeconds(0)).toBe(1);
    expect(clampJumpSeconds(-8)).toBe(1);
    expect(clampJumpSeconds(60)).toBe(60);
    expect(clampJumpSeconds(99)).toBe(60);
    expect(clampJumpSeconds(12.6)).toBe(13);
    expect(clampJumpSeconds(NaN)).toBe(10);
  });

  test('clampHoldRate 2..8 整数', () => {
    expect(clampHoldRate(3)).toBe(3);
    expect(clampHoldRate(1)).toBe(2);
    expect(clampHoldRate(2)).toBe(2);
    expect(clampHoldRate(8)).toBe(8);
    expect(clampHoldRate(12)).toBe(8);
    expect(clampHoldRate(4.6)).toBe(5);
    expect(clampHoldRate(NaN)).toBe(3);
  });

  test('clampRate 0.25..4 并保留两位小数', () => {
    expect(clampRate(1)).toBe(1);
    expect(clampRate(0.1)).toBe(0.25);
    expect(clampRate(9)).toBe(4);
    expect(clampRate(1.333)).toBe(1.33);
    expect(clampRate(NaN)).toBe(1);
  });

  test('normalizeResumePolicy 仅接受 ask/resume/replay', () => {
    expect(normalizeResumePolicy('resume')).toBe('resume');
    expect(normalizeResumePolicy('replay')).toBe('replay');
    expect(normalizeResumePolicy('ask')).toBe('ask');
    expect(normalizeResumePolicy('bogus')).toBe('ask');
    expect(normalizeResumePolicy(undefined)).toBe('ask');
  });

  test('normalizePrefs 对缺失/损坏字段回落默认并 clamp', () => {
    expect(normalizePrefs(null)).toEqual(DEFAULT_PLAYER_PREFS);
    expect(normalizePrefs('bad')).toEqual(DEFAULT_PLAYER_PREFS);
    expect(normalizePrefs({jumpSeconds: 999, holdRate: 1, rememberRate: true, savedRate: 99, resumePolicy: 'replay', autoPip: true}))
      .toEqual({
        jumpSeconds: 60,
        holdRate: 2,
        rememberRate: true,
        savedRate: 4,
        resumePolicy: 'replay',
        autoPip: true,
      });
    expect(normalizePrefs({jumpSeconds: '15', holdRate: '4', rememberRate: 'yes', autoPip: 1}))
      .toEqual({
        jumpSeconds: 15,
        holdRate: 4,
        rememberRate: false,
        savedRate: 1,
        resumePolicy: 'ask',
        autoPip: false,
      });
  });

  test('effectiveRate: 长按临时倍速优先, 否则按记住开关', () => {
    const base = {...DEFAULT_PLAYER_PREFS, savedRate: 1.5};
    expect(effectiveRate(base, true)).toBe(3);
    expect(effectiveRate(base, false)).toBe(1);
    expect(effectiveRate({...base, rememberRate: true}, false)).toBe(1.5);
    expect(effectiveRate({...base, rememberRate: true, holdRate: 8}, true)).toBe(8);
  });

  test('formatRate 展示', () => {
    expect(formatRate(1)).toBe('1.0x');
    expect(formatRate(1.25)).toBe('1.25x');
    expect(formatRate(3)).toBe('3.0x');
  });
});
