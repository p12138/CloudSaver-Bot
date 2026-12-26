import React, {createContext, useCallback, useContext, useEffect, useRef, useState} from 'react';
import AsyncStorage from '@react-native-async-storage/async-storage';

const KEY_BLUR = 'csw.glassBlur';
const KEY_MODE = 'csw.glassMode';
export const GLASS_MIN = 0;
export const GLASS_MAX = 25;
export const GLASS_DEFAULT = 14;
export type GlassMode = 'blur' | 'glass';

interface GlassCtx {
  blur: number;
  mode: GlassMode;
  setBlur: (n: number) => void;
  setMode: (m: GlassMode) => void;
}
const Ctx = createContext<GlassCtx>({
  blur: GLASS_DEFAULT, mode: 'blur', setBlur: () => {}, setMode: () => {},
});
export const useGlass = () => useContext(Ctx);

/** 全局玻璃质感状态：滑块调导航毛玻璃强度，AsyncStorage 持久化。 */
export function GlassProvider({children}: {children: React.ReactNode}) {
  const [blur, setBlurState] = useState(GLASS_DEFAULT);
  const [mode, setModeState] = useState<GlassMode>('blur');

  useEffect(() => {
    Promise.all([
      AsyncStorage.getItem(KEY_BLUR),
      AsyncStorage.getItem(KEY_MODE),
    ]).then(([b, m]) => {
      if (b != null) {
        const n = Number(b);
        if (!Number.isNaN(n)) setBlurState(Math.max(GLASS_MIN, Math.min(GLASS_MAX, Math.round(n))));
      }
      if (m === 'blur' || m === 'glass') setModeState(m);
    }).catch(() => {});
  }, []);

  const setBlur = useCallback((n: number) => {
    const v = Math.max(GLASS_MIN, Math.min(GLASS_MAX, Math.round(n)));
    setBlurState(v);
    AsyncStorage.setItem(KEY_BLUR, String(v)).catch(() => {});
  }, []);
  const setMode = useCallback((m: GlassMode) => {
    setModeState(m);
    AsyncStorage.setItem(KEY_MODE, m).catch(() => {});
  }, []);

  return <Ctx.Provider value={{blur, mode, setBlur, setMode}}>{children}</Ctx.Provider>;
}

