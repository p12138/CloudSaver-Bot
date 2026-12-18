// haptics.ts —— 轻触震动反馈（仅安卓构建；优先原生 performHapticFeedback，回退 Vibration）
// 全局开关由 HapticsContext 驱动：关闭后所有 tick() 直接静默。
import {NativeModules, Platform, Vibration} from 'react-native';

const NativeHaptics = Platform.OS === 'android' ? NativeModules.Haptics : null;

let enabled = true;

export const setHapticEnabled = (v: boolean) => {
  enabled = Boolean(v);
};

export const isHapticEnabled = () => enabled;

// ms 仅用于映射档位（<=6 light / <=9 medium / 否则 strong），不改其它调用点
export const tick = (ms = 8) => {
  if (!enabled || Platform.OS !== 'android') return;
  const kind = ms <= 6 ? 'light' : ms <= 9 ? 'medium' : 'strong';
  try {
    if (NativeHaptics && typeof NativeHaptics.tick === 'function') {
      NativeHaptics.tick(kind); // 原生 View.performHapticFeedback：系统触感通道，延迟低、更顺
    } else {
      Vibration.vibrate(ms); // 兜底：需 AndroidManifest 声明 android.permission.VIBRATE
    }
  } catch (e) {}
};
