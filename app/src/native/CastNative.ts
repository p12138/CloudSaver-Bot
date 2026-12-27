import {NativeModules, Platform} from 'react-native';
import type {CastDevice} from '../player/castLogic';

// CastModule 仅在 Android 实现（DLNA/SSDP 发现 + 状态骨架）；
// iOS 或单测环境走安全兜底，避免未注册模块导致 JS 异常。
const Native = NativeModules.CastModule;
const available = Platform.OS === 'android' && !!Native;

export interface CastState {
  connected: boolean;
  device?: CastDevice;
}

export const CastNative = {
  available,
  discover: (timeoutMs = 2500): Promise<CastDevice[]> =>
    available ? Native.discover(timeoutMs) : Promise.resolve([]),
  connect: (device: CastDevice): Promise<boolean> =>
    available ? Native.connect(device) : Promise.resolve(false),
  disconnect: (): Promise<boolean> =>
    available ? Native.disconnect() : Promise.resolve(false),
  current: (): Promise<CastState> =>
    available ? Native.current() : Promise.resolve({connected: false}),
};
