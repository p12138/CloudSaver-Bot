import React, {createContext, useCallback, useContext, useEffect, useRef, useState} from 'react';
import {View, Text, StyleSheet, Animated} from 'react-native';
import {BlurView} from '@react-native-community/blur';
import {useTheme} from './ThemeContext';

type Tone = 'info' | 'ok' | 'err';
interface ToastItem { id: number; text: string; tone: Tone; }
interface ToastCtx { show: (text: string, tone?: Tone) => void; }
const ToastCtx = createContext<ToastCtx>({show: () => {}});

export function useToast() { return useContext(ToastCtx); }

/** 全局 Toast 容器：最多同时堆叠 3 条，2.4s 自动消散。 */
export function ToastProvider({children}: {children: React.ReactNode}) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const show = useCallback((text: string, tone: Tone = 'info') => {
    if (!text) return;
    const id = Date.now() + Math.random();
    setItems(prev => [...prev.slice(-2), {id, text, tone}]);
    setTimeout(() => setItems(prev => prev.filter(x => x.id !== id)), 2400);
  }, []);
  return (
    <ToastCtx.Provider value={{show}}>
      {children}
      <ToastViewport items={items} />
    </ToastCtx.Provider>
  );
}

/** 消息桥：页面仍用 msg state 驱动业务，这里监听变化转成底部浮层，业务代码零改动。 */
export function ToastBridge({text, tone = 'info'}: {text: string; tone?: Tone}) {
  const {show} = useToast();
  const last = useRef('');
  useEffect(() => {
    if (text && text !== last.current) { last.current = text; show(text, tone); }
    if (!text) last.current = '';
  }, [text, tone, show]);
  return null;
}

function ToastViewport({items}: {items: ToastItem[]}) {
  if (!items.length) return null;
  return (
    <View pointerEvents="none" style={s.viewport}>
      {items.map(x => <ToastRow key={x.id} item={x} />)}
    </View>
  );
}

function ToastRow({item}: {item: ToastItem}) {
  const {theme: t} = useTheme();
  const a = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    Animated.spring(a, {toValue: 1, useNativeDriver: true, speed: 20, bounciness: 6}).start();
  }, [a]);
  const c = item.tone === 'err' ? t.danger : item.tone === 'ok' ? t.ok : t.accent;
  return (
    <Animated.View style={[s.toast, {opacity: a, transform: [{scale: a}]}]}>
      {/* 清透玻璃遮罩：真实模糊 + 极淡白底，外缘一圈细亮光 */}
      <BlurView style={[StyleSheet.absoluteFill, s.toastBlur]} blurType={t.dark ? 'dark' : 'light'} blurAmount={18}
        reducedTransparencyFallbackColor={t.dark ? 'rgba(18,30,44,.72)' : 'rgba(255,255,255,.72)'} />
      <View pointerEvents="none" style={[s.toastTint, {backgroundColor: t.dark ? 'rgba(255,255,255,.08)' : 'rgba(255,255,255,.34)'}]} />
      <View pointerEvents="none" style={s.toastHi} />
      <View style={[s.dot, {backgroundColor: c}]} />
      <Text style={[s.text, {color: t.text}]} numberOfLines={2}>{item.text}</Text>
    </Animated.View>
  );
}

const s = StyleSheet.create({
  viewport: {position: 'absolute', left: 0, right: 0, bottom: 34, alignItems: 'center', zIndex: 9999},
  toast: {minWidth: '58%', maxWidth: '92%', borderRadius: 16, borderWidth: 1, borderColor: 'rgba(255,255,255,.92)',
    flexDirection: 'row', alignItems: 'center', paddingHorizontal: 14, paddingVertical: 11, marginBottom: 8, overflow: 'hidden',
    shadowColor: '#1B3A5E', shadowOpacity: 0.18, shadowRadius: 14, shadowOffset: {width: 0, height: 6}},
  toastBlur: {borderRadius: 16},
  toastTint: {position: 'absolute', top: 0, left: 0, right: 0, bottom: 0},
  toastHi: {position: 'absolute', top: 0, left: 14, right: 14, height: 1, backgroundColor: 'rgba(255,255,255,.95)'},
  dot: {width: 7, height: 7, borderRadius: 4, marginRight: 10},
  text: {flex: 1, fontSize: 13, fontWeight: '600'},
});
