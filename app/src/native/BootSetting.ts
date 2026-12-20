import {NativeModules, Platform} from 'react-native';

// BootSetting 原生模块只在 Android 实现（开机自启开关 + MIUI 引导）；iOS 从未注册。
// 若在 iOS 直接调 Native.xxx（undefined）会抛未捕获异常导致启动闪退，故统一安全封装。
const Native = NativeModules.BootSetting;
const available = Platform.OS === 'android' && !!Native;

export const BootSetting = {
  isEnabled: (): Promise<boolean> =>
    available ? Native.isEnabled() : Promise.resolve(false),
  setEnabled: (v: boolean): Promise<boolean> =>
    available ? Native.setEnabled(v) : Promise.resolve(false),
  // 1=已放行 / 0=未放行 / -1=未知
  isBackgroundAllowed: (): Promise<number> =>
    available ? Native.isBackgroundAllowed() : Promise.resolve(-1),
  openAutoStartSettings: (): Promise<boolean> =>
    available ? Native.openAutoStartSettings() : Promise.resolve(false),
  openAppDetails: (): Promise<boolean> =>
    available ? Native.openAppDetails() : Promise.resolve(false),
};
