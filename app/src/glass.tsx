import React, {createContext, useCallback, useContext, useEffect, useRef, useState} from 'react';
import {PanResponder, StyleSheet, View} from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import {useTheme} from './ThemeContext';
import {tick} from './haptics';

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

/** 横向滑块：自研 PanResponder，手柄用数值 left 定位（不用百分比 transform，规避 0.3.4 闪退）。 */
export function GlassSlider() {
  const {theme: t} = useTheme();
  const {blur, setBlur} = useGlass();
  const [barWidth, setBarWidth] = useState(0);
  const barWidthRef = useRef(0);
  const last = useRef(blur);
  const setBlurRef = useRef(setBlur);
  setBlurRef.current = setBlur;

  const apply = useCallback((localX: number) => {
    const w = barWidthRef.current;
    if (w <= 0) return;
    const ratio = Math.max(0, Math.min(1, localX / w));
    const v = Math.round(ratio * (GLASS_MAX - GLASS_MIN) + GLASS_MIN);
    if (v !== last.current) { last.current = v; setBlurRef.current(v); }
  }, []);

  const pan = useRef(PanResponder.create({
    onStartShouldSetPanResponder: () => true,
    onMoveShouldSetPanResponder: (_e: any, g: any) =>
      Math.abs(g.dx) > 6 && Math.abs(g.dx) > Math.abs(g.dy) * 1.2,
    onPanResponderGrant: (_e: any, g: any) => { tick(8); apply(g.x0); },
    onPanResponderMove: (_e: any, g: any) => { apply(g.x0 + g.dx); },
    onPanResponderTerminationRequest: () => false,
  })).current;

  const ratio = barWidth > 0 ? (blur - GLASS_MIN) / (GLASS_MAX - GLASS_MIN) : 0;
  const thumbLeft = Math.max(0, Math.min(barWidth - 18, ratio * barWidth - 9));
  return (
    <View style={s.wrap}>
      <View {...pan.panHandlers}
        onLayout={e => { const w = e.nativeEvent.layout.width; barWidthRef.current = w; setBarWidth(w); }}
        style={[s.track, {backgroundColor: t.inputBg, borderColor: t.line}]}>
        <View style={[s.fill, {width: ratio * barWidth, backgroundColor: t.accent}]} />
        <View style={[s.thumb, {left: thumbLeft, backgroundColor: t.accent, borderColor: t.panel}]} />
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  wrap: {paddingVertical: 8},
  track: {height: 34, borderRadius: 17, borderWidth: 1, justifyContent: 'center', paddingHorizontal: 2},
  fill: {position: 'absolute', left: 2, top: 2, bottom: 2, borderRadius: 15},
  thumb: {position: 'absolute', top: 6, width: 18, height: 18, borderRadius: 9, borderWidth: 2},
});
