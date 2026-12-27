// prefsStore.ts —— F02/F03/F07/F08 偏好持久化(AsyncStorage)
import AsyncStorage from '@react-native-async-storage/async-storage';
import {DEFAULT_PLAYER_PREFS, normalizePrefs, PlayerPrefs} from './preferences';

const KEY = '@cloudsaver/player/prefs/v1';

export async function loadPlayerPrefs(): Promise<PlayerPrefs> {
  try {
    const raw = await AsyncStorage.getItem(KEY);
    if (!raw) {
      return {...DEFAULT_PLAYER_PREFS};
    }
    return normalizePrefs(JSON.parse(raw));
  } catch (e) {
    return {...DEFAULT_PLAYER_PREFS};
  }
}

export async function savePlayerPrefs(prefs: PlayerPrefs): Promise<void> {
  try {
    await AsyncStorage.setItem(KEY, JSON.stringify(normalizePrefs(prefs)));
  } catch (e) {
    // 持久化失败不阻塞播放
  }
}
