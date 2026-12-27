// infoBar.ts —— F09 顶栏信息条纯函数(网速/时钟/Wi-Fi 文案)
export interface DeviceStatus {
  wifi: boolean;
  network: string;
  batteryLevel: number;
  charging: boolean;
  rxBytes: number;
}

export function computeRxBytesPerSec(prevBytes: number, currBytes: number, dtMs: number): number {
  if (!Number.isFinite(prevBytes) || !Number.isFinite(currBytes) || !Number.isFinite(dtMs)) {
    return 0;
  }
  if (dtMs <= 0) {
    return 0;
  }
  const delta = currBytes - prevBytes;
  return delta > 0 ? delta / (dtMs / 1000) : 0;
}

export function formatSpeed(bytesPerSec: number): string {
  if (!Number.isFinite(bytesPerSec) || bytesPerSec <= 0) {
    return '0 KB/s';
  }
  if (bytesPerSec >= 1024 * 1024) {
    return (bytesPerSec / (1024 * 1024)).toFixed(1) + ' MB/s';
  }
  return Math.round(bytesPerSec / 1024) + ' KB/s';
}

export function formatClock(date: Date): string {
  if (!(date instanceof Date) || !Number.isFinite(date.getTime())) {
    return '--:--';
  }
  return String(date.getHours()).padStart(2, '0') + ':' + String(date.getMinutes()).padStart(2, '0');
}

export function wifiLabel(status: Pick<DeviceStatus, 'wifi' | 'network'> | null): string {
  if (!status) {
    return '未知';
  }
  if (status.wifi) {
    return '已连接';
  }
  if (status.network === 'mobile') {
    return '移动网络';
  }
  if (status.network === 'none') {
    return '未连接';
  }
  return '其他网络';
}

export function batteryLabel(status: Pick<DeviceStatus, 'batteryLevel' | 'charging'> | null): string {
  if (!status || !Number.isFinite(status.batteryLevel) || status.batteryLevel < 0) {
    return '--%';
  }
  return Math.round(status.batteryLevel) + '%' + (status.charging ? ' ⚡' : '');
}
