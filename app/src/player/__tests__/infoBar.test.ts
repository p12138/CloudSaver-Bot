// infoBar 单测 —— F09 网速 / 时钟 / Wi-Fi / 电量文案
import {describe, expect, test} from '@jest/globals';
import {
  batteryLabel,
  computeRxBytesPerSec,
  formatClock,
  formatSpeed,
  wifiLabel,
} from '../infoBar';

describe('F09 infoBar', () => {
  test('computeRxBytesPerSec 按时间差计算且不回退为负', () => {
    expect(computeRxBytesPerSec(1000, 3048, 1000)).toBeCloseTo(2048, 5);
    expect(computeRxBytesPerSec(1000, 1000, 1000)).toBe(0);
    expect(computeRxBytesPerSec(3000, 1000, 1000)).toBe(0);
    expect(computeRxBytesPerSec(0, 1000, 0)).toBe(0);
    expect(computeRxBytesPerSec(NaN, 1000, 1000)).toBe(0);
  });

  test('formatSpeed KB/s 与 MB/s', () => {
    expect(formatSpeed(0)).toBe('0 KB/s');
    expect(formatSpeed(-5)).toBe('0 KB/s');
    expect(formatSpeed(2048)).toBe('2 KB/s');
    expect(formatSpeed(1536 * 1024)).toBe('1.5 MB/s');
  });

  test('formatClock HH:mm 与非法日期', () => {
    const d = new Date(2026, 0, 1, 9, 5, 0);
    expect(formatClock(d)).toBe('09:05');
    const e = new Date(2026, 0, 1, 23, 59, 0);
    expect(formatClock(e)).toBe('23:59');
    expect(formatClock(new Date(NaN))).toBe('--:--');
  });

  test('wifiLabel 与 batteryLabel', () => {
    expect(wifiLabel(null)).toBe('未知');
    expect(wifiLabel({wifi: true, network: 'wifi'})).toBe('已连接');
    expect(wifiLabel({wifi: false, network: 'mobile'})).toBe('移动网络');
    expect(wifiLabel({wifi: false, network: 'none'})).toBe('未连接');
    expect(wifiLabel({wifi: false, network: 'other'})).toBe('其他网络');
    expect(batteryLabel(null)).toBe('--%');
    expect(batteryLabel({batteryLevel: 86, charging: false})).toBe('86%');
    expect(batteryLabel({batteryLevel: 86, charging: true})).toBe('86% ⚡');
    expect(batteryLabel({batteryLevel: -1, charging: false})).toBe('--%');
  });
});
