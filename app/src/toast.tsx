import React, {createContext, useCallback, useContext, useEffect, useRef, useState} from 'react';
import {View, Text, StyleSheet, Animated} from 'react-native';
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
    <Animated.View style={[s.toast, {backgroundColor: t.panel, borderColor: c,
      opacity: a, transform: [{scale: a}]}]}>
      <View style={[s.dot, {backgroundColor: c}]} />
      <Text style={[s.text, {color: t.text}]} numberOfLines={2}>{item.text}</Text>
    </Animated.View>
  );
}

const s = StyleSheet.create({
  viewport: {position: 'absolute', left: 0, right: 0, bottom: 34, alignItems: 'center', zIndex: 9999},
  toast: {minWidth: '58%', maxWidth: '92%', borderRadius: 12, borderWidth: 1, flexDirection: 'row',
    alignItems: 'center', paddingHorizontal: 14, paddingVertical: 11, marginBottom: 8},
  dot: {width: 7, height: 7, borderRadius: 4, marginRight: 10},
  text: {flex: 1, fontSize: 13, fontWeight: '600'},
});
