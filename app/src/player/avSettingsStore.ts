// avSettingsStore.ts —— F10/F13/F14/F15 音轨与字幕偏好持久化(AsyncStorage)
import AsyncStorage from '@react-native-async-storage/async-storage';
import {AvPrefs, DEFAULT_AV_PREFS, normalizeAvPrefs} from './avSettings';

const KEY = '@cloudsaver/player/av/v1';

export async function loadAvPrefs(): Promise<AvPrefs> {
  try {
    const raw = await AsyncStorage.getItem(KEY);
    if (!raw) return {...DEFAULT_AV_PREFS, eq: {...DEFAULT_AV_PREFS.eq}};
    return normalizeAvPrefs(JSON.parse(raw));
  } catch (e) {
    return {...DEFAULT_AV_PREFS, eq: {...DEFAULT_AV_PREFS.eq}};
  }
}

export async function saveAvPrefs(prefs: AvPrefs): Promise<void> {
  try {
    await AsyncStorage.setItem(KEY, JSON.stringify(normalizeAvPrefs(prefs)));
  } catch (e) {
    // 持久化失败不阻塞播放
  }
}
