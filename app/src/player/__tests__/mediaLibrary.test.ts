import {describe, expect, test} from '@jest/globals';
import {
  formatBytes, isVideoPath, joinMediaPath, normalizeMediaPath, parentMediaPath,
} from '../mediaLibrary';

describe('mediaLibrary', () => {
  test('normalizeMediaPath strips /dav and duplicate slashes', () => {
    expect(normalizeMediaPath('')).toBe('/');
    expect(normalizeMediaPath('/dav')).toBe('/');
    expect(normalizeMediaPath('/dav/影视/a.mkv')).toBe('/影视/a.mkv');
    expect(normalizeMediaPath('/a//b/./c.mkv')).toBe('/a/b/c.mkv');
  });
  test('isVideoPath matches video extensions only', () => {
    expect(isVideoPath('/a/B.MKV')).toBe(true);
    expect(isVideoPath('/a/b.mp4')).toBe(true);
    expect(isVideoPath('/a/cover.jpg')).toBe(false);
  });
  test('parentMediaPath walks up', () => {
    expect(parentMediaPath('/')).toBe('/');
    expect(parentMediaPath('/影视')).toBe('/');
    expect(parentMediaPath('/影视/S01/a.mkv')).toBe('/影视/S01');
  });
  test('joinMediaPath combines base and name', () => {
    expect(joinMediaPath('/', '影视')).toBe('/影视');
    expect(joinMediaPath('/影视', '/a.mkv')).toBe('/影视/a.mkv');
  });
  test('formatBytes formats units', () => {
    expect(formatBytes(0)).toBe('—');
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(1536)).toBe('1.5 KB');
    expect(formatBytes(1024 * 1024 * 1024 * 2)).toBe('2 GB');
  });
});
