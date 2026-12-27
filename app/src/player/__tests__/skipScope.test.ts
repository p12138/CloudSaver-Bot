// skipScope.test.ts —— P3 单片 F06 作用域 Jest 单测
import {describe, expect, test} from '@jest/globals';
import {isSkipConfigured, resolveSkipScope, skipScopeLabel} from '../skipScope';

describe('skipScope', () => {
  test('file config overrides global', () => {
    const r = resolveSkipScope(
      {introEnd: 90, outroStart: 2400, autoSkip: false},
      {introEnd: 30, outroStart: 0, autoSkip: true},
    );
    expect(r.scope).toBe('file');
    expect(r.config).toEqual({introEnd: 90, outroStart: 2400, autoSkip: false});
    expect(skipScopeLabel(r.scope)).toBe('本片');
  });

  test('falls back to global then default', () => {
    expect(resolveSkipScope(null, {introEnd: 45, outroStart: 0, autoSkip: true}).scope)
      .toBe('global');
    const d = resolveSkipScope({introEnd: 0, outroStart: 0, autoSkip: true}, null);
    expect(d.scope).toBe('default');
    expect(d.config.autoSkip).toBe(true);
  });

  test('isSkipConfigured', () => {
    expect(isSkipConfigured({introEnd: 1, outroStart: 0, autoSkip: false})).toBe(true);
    expect(isSkipConfigured({introEnd: 0, outroStart: 0, autoSkip: true})).toBe(false);
    expect(isSkipConfigured(null)).toBe(false);
  });
});
