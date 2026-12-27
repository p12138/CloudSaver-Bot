// progressWriteback.test.ts —— P3 进度回写纯逻辑 Jest 单测
import {describe, expect, test} from '@jest/globals';
import {
  effectiveItemProgress, progressForPath, progressPercent, resolveProgress, shouldWriteProgress,
} from '../progressWriteback';
import {normalizeStatePath} from '../skipScope';

describe('progressWriteback', () => {
  test('normalizeStatePath', () => {
    expect(normalizeStatePath('/dav/影视/A.mkv')).toBe('/影视/A.mkv');
    expect(normalizeStatePath('/dav')).toBe('/');
    expect(normalizeStatePath('http://127.0.0.1:5246/dav/%E5%BD%B1%E8%A7%86/A.mkv'))
      .toBe('/影视/A.mkv');
  });

  test('shouldWriteProgress throttles and skips near end', () => {
    expect(shouldWriteProgress(10000, 7000, 42, 2700)).toBe(true);
    expect(shouldWriteProgress(8000, 7000, 42, 2700)).toBe(false);
    expect(shouldWriteProgress(20000, 7000, 0, 2700)).toBe(false);
    expect(shouldWriteProgress(20000, 7000, 2698, 2700)).toBe(false);
    expect(shouldWriteProgress(20000, 7000, 42, 2700, 0)).toBe(true);
  });

  test('progressPercent', () => {
    expect(progressPercent(135, 2700)).toBe(5);
    expect(progressPercent(0, 2700)).toBe(0);
    expect(progressPercent(100, 0)).toBe(0);
  });

  test('resolveProgress and progressForPath', () => {
    expect(resolveProgress(42, {time: 120, duration: 2700})).toBe(120);
    expect(resolveProgress(180, {time: 120, duration: 2700})).toBe(180);
    const state = {progress: {'/影视/A.mkv': {time: 88, duration: 2700}},
      skip: {}, progress_count: 1, skip_count: 0};
    expect(progressForPath(state, '/dav/影视/A.mkv')?.time).toBe(88);
    expect(progressForPath(state, '/影视/B.mkv')).toBeNull();
  });
});

describe('effectiveItemProgress', () => {
  const files = [{path: '/影视/A.mkv', url: '/dav/%E5%BD%B1%E8%A7%86/A.mkv'}];

  test('remote state wins and cleared progress is not revived by local', () => {
    const empty = {progress: {}, skip: {}};
    expect(effectiveItemProgress(files, empty, {'/影视/A.mkv': 300}, 300)).toBe(0);
    const active = {progress: {'/影视/A.mkv': {time: 88, duration: 2700}}, skip: {}};
    expect(effectiveItemProgress(files, active, {'/影视/A.mkv': 300}, 300)).toBe(88);
  });

  test('falls back to local only when remote state is unavailable', () => {
    expect(effectiveItemProgress(files, null, {'/影视/A.mkv': 120}, 80)).toBe(120);
    expect(effectiveItemProgress(files, null, {}, 80)).toBe(80);
  });
});
