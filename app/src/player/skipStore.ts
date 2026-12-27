// skipStore.ts —— F06 跳过片头片尾配置持久化(AsyncStorage)
import AsyncStorage from '@react-native-async-storage/async-storage';
import {DEFAULT_SKIP_CONFIG, SkipConfig} from './skipLogic';
import {normalizeStatePath} from './skipScope';

const KEY = '@cloudsaver/player/skipCfg/v1';

export async function loadSkipConfig(): Promise<SkipConfig> {
  try {
    const raw = await AsyncStorage.getItem(KEY);
    if (!raw) {
      return {...DEFAULT_SKIP_CONFIG};
    }
    const o = JSON.parse(raw);
    return {
      introEnd: Number(o.introEnd) || 0,
      outroStart: Number(o.outroStart) || 0,
      autoSkip: o.autoSkip !== false,
    };
  } catch (e) {
    return {...DEFAULT_SKIP_CONFIG};
  }
}

export async function saveSkipConfig(cfg: SkipConfig): Promise<void> {
  try {
    await AsyncStorage.setItem(KEY, JSON.stringify(cfg));
  } catch (e) {
    // 持久化失败不阻塞播放
  }
}


// P3 单片 F06：按规范化 /dav 路径独立持久化，不覆盖全局默认
const FILE_PREFIX = '@cloudsaver/player/skipPath/v1/';

export function skipPathKey(path: string): string {
  return FILE_PREFIX + encodeURIComponent(normalizeStatePath(path));
}

export async function loadSkipConfigForPath(path: string): Promise<SkipConfig | null> {
  try {
    const raw = await AsyncStorage.getItem(skipPathKey(path));
    if (!raw) return null;
    const o = JSON.parse(raw);
    return {
      introEnd: Number(o.introEnd) || 0,
      outroStart: Number(o.outroStart) || 0,
      autoSkip: o.autoSkip !== false,
    };
  } catch (e) {
    return null;
  }
}

export async function saveSkipConfigForPath(path: string, cfg: SkipConfig): Promise<void> {
  try {
    await AsyncStorage.setItem(skipPathKey(path), JSON.stringify(cfg));
  } catch (e) {
    // 持久化失败不阻塞播放
  }
}

export async function clearSkipConfigForPath(path: string): Promise<void> {
  try {
    await AsyncStorage.removeItem(skipPathKey(path));
  } catch (e) {
    // 清理失败不阻塞播放
  }
}
