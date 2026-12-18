// HapticsContext.tsx —— 全局「震动反馈」开关：AsyncStorage 持久化，立即驱动 haptics.tick。
import React, {createContext, useCallback, useContext, useEffect, useState} from 'react';
import AsyncStorage from '@react-native-async-storage/async-storage';
import {setHapticEnabled, tick} from './haptics';

const KEY = 'csw.haptics';
interface HapticsCtx {
  enabled: boolean;
  setEnabled: (v: boolean) => void;
}
const Ctx = createContext<HapticsCtx>({enabled: true, setEnabled: () => {}});
export const useHaptics = () => useContext(Ctx);

export function HapticsProvider({children}: {children: React.ReactNode}) {
  const [enabled, setEnabledState] = useState(true);

  useEffect(() => {
    AsyncStorage.getItem(KEY).then(v => {
      if (v === '0') {
        setEnabledState(false);
        setHapticEnabled(false);
      }
    }).catch(() => {});
  }, []);

  const setEnabled = useCallback((v: boolean) => {
    setEnabledState(v);
    setHapticEnabled(v);
    if (v) tick(8); // 重新开启时给一下确认反馈
    AsyncStorage.setItem(KEY, v ? '1' : '0').catch(() => {});
  }, []);

  return <Ctx.Provider value={{enabled, setEnabled}}>{children}</Ctx.Provider>;
}
