import {NativeModules, Platform} from 'react-native';

// IconSwitch 原生模块只在 Android 实现（activity-alias 切换桌面图标）；iOS 从未注册。
// 在 iOS 直接调 Native.xxx（undefined）会抛未捕获 JS 异常导致启动闪退，故统一走安全封装。
const Native = NativeModules.IconSwitch;
const available = Platform.OS === 'android' && !!Native;

const unavailable = (): Promise<boolean> => Promise.resolve(false);

export const IconSwitch = {
  /** 切换桌面图标。key: flux | aurora | ember | glacier。成功 resolve(true)。 */
  setIcon: (key: 'flux' | 'aurora' | 'ember' | 'glacier'): Promise<boolean> =>
    available ? Native.setIcon(key) : unavailable(),
};
