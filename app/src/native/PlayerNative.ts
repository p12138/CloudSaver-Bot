import {NativeModules, Platform} from 'react-native';
import type {DeviceStatus} from '../player/infoBar';

// PlayerNative 原生模块只在 Android 实现（窗口亮度 / 屏幕方向 / Wi-Fi·电量·流量统计）；
// iOS 或测试环境走安全兜底，避免未注册模块导致 JS 异常。
const Native = NativeModules.PlayerNative;
const available = Platform.OS === 'android' && !!Native;

export type OrientationMode = 'portrait' | 'landscape' | 'auto';

export const PlayerNative = {
  available,
  setBrightness: (value: number): Promise<number> =>
    available ? Native.setBrightness(value) : Promise.resolve(value),
  resetBrightness: (): Promise<boolean> =>
    available ? Native.resetBrightness() : Promise.resolve(false),
  getBrightness: (): Promise<number> =>
    available ? Native.getBrightness() : Promise.resolve(1),
  setOrientation: (mode: OrientationMode): Promise<boolean> =>
    available ? Native.setOrientation(mode) : Promise.resolve(false),
  isPipSupported: (): Promise<boolean> =>
    available ? Native.isPipSupported() : Promise.resolve(false),
  getDeviceStatus: (): Promise<DeviceStatus | null> =>
    available ? Native.getDeviceStatus() : Promise.resolve(null),
};
