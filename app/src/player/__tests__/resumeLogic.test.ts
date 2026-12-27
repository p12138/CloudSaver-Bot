// resumeLogic 单测 —— F07 续播策略 / 起始点 / URI key
import {describe, expect, test} from '@jest/globals';
import {
  clampProgress,
  decideResume,
  isResumableProgress,
  progressKey,
  RESUME_MIN_SECONDS,
  resolveStartAt,
} from '../resumeLogic';

describe('F07 resumeLogic', () => {
  test('isResumableProgress 最小进度与临近结尾判断', () => {
    expect(RESUME_MIN_SECONDS).toBe(5);
    expect(isResumableProgress(0)).toBe(false);
    expect(isResumableProgress(4.9)).toBe(false);
    expect(isResumableProgress(5)).toBe(true);
    expect(isResumableProgress(72)).toBe(true);
    expect(isResumableProgress(NaN)).toBe(false);
    expect(isResumableProgress(176, 180)).toBe(false); // 距结尾 4s, 视为看完
    expect(isResumableProgress(174, 180)).toBe(true);
    expect(isResumableProgress(174, 0)).toBe(true); // 时长未知时只看最小进度
  });

  test('decideResume Ask / Resume / Replay 三种策略', () => {
    expect(decideResume('ask', 72)).toEqual({action: 'ask', time: 72});
    expect(decideResume('resume', 72)).toEqual({action: 'resume', time: 72});
    expect(decideResume('replay', 72)).toEqual({action: 'replay', time: 0});
    expect(decideResume('ask', 2)).toEqual({action: 'none', time: 0});
    expect(decideResume('resume', 178, 180)).toEqual({action: 'none', time: 0});
  });

  test('resolveStartAt 拿到真实时长后 clamp / 临近结尾归零', () => {
    expect(resolveStartAt(72, 180)).toBe(72);
    expect(resolveStartAt(200, 180)).toBe(0); // 超过结尾视为看完
    expect(resolveStartAt(176, 180)).toBe(0);
    expect(resolveStartAt(0, 180)).toBe(0);
    expect(resolveStartAt(72, 0)).toBe(72);
    expect(resolveStartAt(NaN, 180)).toBe(0);
  });

  test('progressKey 按 URI 区分且编码特殊字符', () => {
    const a = progressKey('http://127.0.0.1:5246/dav/a.mp4');
    const b = progressKey('http://127.0.0.1:5246/dav/b.mp4');
    expect(a).not.toBe(b);
    expect(a.startsWith('@cloudsaver/player/progress/v1/')).toBe(true);
    expect(progressKey('http://x/a b#1.mp4')).toContain('a%20b%231.mp4');
  });

  test('clampProgress 取整且非负', () => {
    expect(clampProgress(72.9)).toBe(72);
    expect(clampProgress(-3)).toBe(0);
    expect(clampProgress(NaN)).toBe(0);
  });
});
