// progressStore.ts —— F07 按片源 URI 持久化上次播放进度(AsyncStorage)
import AsyncStorage from '@react-native-async-storage/async-storage';
import {clampProgress, progressKey} from './resumeLogic';

export async function loadProgress(uri: string): Promise<number> {
  try {
    if (!uri) {
      return 0;
    }
    const raw = await AsyncStorage.getItem(progressKey(uri));
    if (!raw) {
      return 0;
    }
    const o = JSON.parse(raw);
    return clampProgress(Number(o && o.time));
  } catch (e) {
    return 0;
  }
}

export async function saveProgress(uri: string, time: number): Promise<void> {
  try {
    const t = clampProgress(time);
    if (!uri || t <= 0) {
      return;
    }
    await AsyncStorage.setItem(progressKey(uri), JSON.stringify({time: t, updatedAt: Date.now()}));
  } catch (e) {
    // 持久化失败不阻塞播放
  }
}

export async function clearProgress(uri: string): Promise<void> {
  try {
    if (!uri) {
      return;
    }
    await AsyncStorage.removeItem(progressKey(uri));
  } catch (e) {
    // 清理失败不阻塞播放
  }
}
