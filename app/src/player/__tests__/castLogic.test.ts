import {describe, expect, test} from '@jest/globals';
import {castFailurePhase, castStatusText, dedupeDevices} from '../castLogic';

describe('castLogic', () => {
  test('dedupeDevices removes duplicates and fills defaults', () => {
    const rows = [
      {id: 'a', name: '电视', address: '192.168.1.2'},
      {id: 'a', name: '电视重复', address: '192.168.1.2'},
      {name: '无 id 设备', address: '192.168.1.9'},
      null,
    ];
    const out = dedupeDevices(rows);
    expect(out.length).toBe(2);
    expect(out[0].name).toBe('电视');
    expect(out[0].type).toBe('DLNA');
    expect(out[1].id).toBe('192.168.1.9');
  });
  test('castStatusText covers all phases', () => {
    expect(castStatusText('scanning')).toBe('扫描中…');
    expect(castStatusText('found', 3)).toBe('发现 3 台设备');
    expect(castStatusText('empty')).toBe('未发现设备');
    expect(castStatusText('permission')).toBe('权限未授予');
    expect(castStatusText('timeout')).toBe('发现超时');
    expect(castStatusText('connected')).toBe('已连接（骨架，不推流）');
  });
  test('castFailurePhase classifies permission and timeout', () => {
    expect(castFailurePhase(new Error('Permission denied'))).toBe('permission');
    expect(castFailurePhase(new Error('Socket timeout'))).toBe('timeout');
    expect(castFailurePhase(new Error('unknown'))).toBe('empty');
  });
});
