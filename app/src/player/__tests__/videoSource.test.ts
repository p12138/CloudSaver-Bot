// videoSource 单测 —— WebDAV 片源与认证头
import {describe, expect, test} from '@jest/globals';
import {
  base64Utf8,
  buildBasicAuth,
  buildWebdavUrl,
  resolveWebdavHost,
  resolveWebdavPort,
} from '../videoSource';

describe('videoSource', () => {
  test('resolveWebdavHost 优先级: 手动 > detected_hosts > host', () => {
    const st = {host: '10.0.0.1', detected_hosts: ['192.168.1.91'], port: 5246};
    expect(resolveWebdavHost(st, ' 127.0.0.1 ')).toBe('127.0.0.1');
    expect(resolveWebdavHost(st, '')).toBe('192.168.1.91');
    expect(resolveWebdavHost({host: '10.0.0.1'}, '')).toBe('10.0.0.1');
    expect(resolveWebdavHost(null, '')).toBe('');
  });

  test('resolveWebdavPort 兜底 5246', () => {
    expect(resolveWebdavPort({port: 5247}, '')).toBe(5247);
    expect(resolveWebdavPort({port: 5247}, '5248')).toBe(5248);
    expect(resolveWebdavPort(null, '')).toBe(5246);
  });

  test('buildWebdavUrl 完整 URL 原样返回', () => {
    expect(buildWebdavUrl(' https://example.com/a.mp4 ', '127.0.0.1', 5246))
      .toBe('https://example.com/a.mp4');
  });

  test('buildWebdavUrl 相对路径拼接 /dav 并编码中文/空格/#', () => {
    expect(buildWebdavUrl('/夸克/电影 4K/a#1.mp4', '127.0.0.1', 5246))
      .toBe('http://127.0.0.1:5246/dav/%E5%A4%B8%E5%85%8B/%E7%94%B5%E5%BD%B1%204K/a%231.mp4');
    expect(buildWebdavUrl('', '127.0.0.1', 5246)).toBe('http://127.0.0.1:5246/dav');
  });

  test('base64Utf8 ASCII 与 UTF-8 向量', () => {
    expect(base64Utf8('lw:lw123@')).toBe('bHc6bHcxMjNA');
    expect(base64Utf8('用户:密码')).toBe('55So5oi3OuWvhueggQ==');
  });

  test('buildBasicAuth 空用户名返回 undefined', () => {
    expect(buildBasicAuth('', '123')).toBe(undefined);
    expect(buildBasicAuth('lw', 'lw123@')).toBe('Basic bHc6bHcxMjNA');
  });
});
