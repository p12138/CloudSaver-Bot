// GlassDock.tsx —— 底部半透明玻璃底栏 + 五项 + 玻璃镜片（媒体库位于中间项）
// 行为对齐 design-demos/v3/glass-dock-nav.html：
//   · 镜片初始叠在第一项；点击其它项会拉长滑过去并带一点过冲回弹
//   · 按住底栏横向拖动：镜片跟手，越快越宽越扁；停手速度衰减 → 镜片在指下收窄回 1×1
//   · 松手才切换页面：吸附最近项（带一点过冲），拖动中只高亮候选图标
//   · 罩到的图标原位放大变亮（橙色 + 放大 + 光晕）
import React, {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {
  Animated, Easing, LayoutChangeEvent, PanResponder, Pressable, StyleSheet, Text, View,
} from 'react-native';
import {useTheme} from './ThemeContext';
import {tick} from './haptics';

export interface DockItem { label: string; icon: string; }
export const DOCK_ITEMS: DockItem[] = [
  {label: '片库', icon: '⌂'},
  {label: '追更', icon: '▤'},
  {label: '媒体库', icon: '▶'},
  {label: '网盘', icon: '◫'},
  {label: '设置', icon: '◎'},
];
const PAD = 6;
const LENS_H = 54;
const ORANGE = '#FF8A33';

interface Props {
  tab: number;
  onChange: (index: number) => void;
}

export default function GlassDock({tab, onChange}: Props) {
  const {theme: t} = useTheme();
  const dark = !!t.dark;
  const [barW, setBarW] = useState(0);
  const [hover, setHover] = useState<number | null>(null);

  const itemW = barW > 0 ? (barW - PAD * 2) / DOCK_ITEMS.length : 0;
  const itemWRef = useRef(0);
  itemWRef.current = itemW;
  const tabRef = useRef(tab);
  tabRef.current = tab;
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;
  const hoverRef = useRef<number | null>(null);

  const lensX = useRef(new Animated.Value(0)).current;
  const ulStretch = useRef(new Animated.Value(1)).current;
  const lensSX = useRef(new Animated.Value(1)).current;
  const lensSY = useRef(new Animated.Value(1)).current;
  const posRef = useRef(0);
  const pxRef = useRef(0);
  const velRef = useRef(0);
  const sxRef = useRef(1);
  const syRef = useRef(1);
  const draggingRef = useRef(false);
  const dragStartRef = useRef(0);
  const lastXRef = useRef(0);
  const lastTRef = useRef(0);
  const placedRef = useRef(false);
  const mountedRef = useRef(true);

  useEffect(() => {
    return () => { mountedRef.current = false; };
  }, []);

  const clampPos = useCallback((v: number) => {
    const iw = itemWRef.current || 1;
    return Math.max(0, Math.min(iw * (DOCK_ITEMS.length - 1), v));
  }, []);

  const nearestIdx = useCallback((pos: number) => {
    const iw = itemWRef.current;
    return iw > 0 ? Math.max(0, Math.min(DOCK_ITEMS.length - 1, Math.round(pos / iw))) : 0;
  }, []);

  const setHoverIdx = useCallback((idx: number | null) => {
    if (hoverRef.current === idx) return;
    hoverRef.current = idx;
    setHover(idx);
  }, []);

  // 拖动时的速度 → 宽扁形变：直接在 onPanResponderMove 里按速度算 scale（原生驱动，无 rAF 循环）

  const animateTo = useCallback((idx: number, stretch: boolean) => {
    const iw = itemWRef.current;
    if (iw <= 0) return;
    posRef.current = idx * iw;
    pxRef.current = idx * iw;
    Animated.spring(lensX, {
      toValue: idx * iw, useNativeDriver: true, speed: 16, bounciness: 8,
    }).start();
    if (stretch) {
      Animated.sequence([
        Animated.timing(lensSX, {toValue: 1.30, duration: 130, easing: Easing.out(Easing.cubic), useNativeDriver: true}),
        Animated.spring(lensSX, {toValue: 1, useNativeDriver: true, speed: 14, bounciness: 8}),
      ]).start();
      Animated.sequence([
        Animated.timing(lensSY, {toValue: 0.84, duration: 130, easing: Easing.out(Easing.cubic), useNativeDriver: true}),
        Animated.spring(lensSY, {toValue: 1, useNativeDriver: true, speed: 14, bounciness: 8}),
      ]).start();
    } else {
      Animated.spring(lensSX, {toValue: 1, useNativeDriver: true, speed: 16, bounciness: 8}).start();
      Animated.spring(lensSY, {toValue: 1, useNativeDriver: true, speed: 16, bounciness: 8}).start();
    }
  }, [lensSX, lensSY, lensX]);

  const finishDrag = useCallback(() => {
    if (!draggingRef.current) return;
    draggingRef.current = false;
    const idx = nearestIdx(posRef.current);
    // 多 tab 跨格拖动（追更→网盘 / 设置→网盘）只触发一次 onChange + 一次原生 spring，
    // 不再叠加 animateTo 的第二套 spring；单格回位才做形变弹回
    if (idx !== tabRef.current) {
      tick(10);
      onChangeRef.current(idx);
    } else {
      setHoverIdx(null);
      animateTo(idx, true);
    }
  }, [animateTo, nearestIdx, setHoverIdx]);

  const pan = useMemo(() => PanResponder.create({
    onStartShouldSetPanResponder: () => false,
    onMoveShouldSetPanResponderCapture: (_e, g) => Math.abs(g.dx) > 3 && Math.abs(g.dx) > Math.abs(g.dy) * 1.1,
    onPanResponderTerminationRequest: () => false,
    onPanResponderGrant: (_e, g) => {
      const iw = itemWRef.current;
      if (iw <= 0) return;
      draggingRef.current = true;
      // 无缝从当前镜片位置接手，不再 setValue 强拉回 tab 起点（消除起手跳动）
      lensX.stopAnimation(v => { pxRef.current = v; });
      dragStartRef.current = pxRef.current - g.dx;
      posRef.current = clampPos(dragStartRef.current + g.dx);
      lensSX.stopAnimation(v => { sxRef.current = v; });
      lensSY.stopAnimation(v => { syRef.current = v; });
      lastXRef.current = g.moveX;
      lastTRef.current = Date.now();
      velRef.current = 0;
      tick(6);
    },
    onPanResponderMove: (_e, g) => {
      if (!draggingRef.current) return;
      const pos = clampPos(dragStartRef.current + g.dx);
      posRef.current = pos;
      lensX.setValue(pos);
      const now = Date.now();
      const dt = Math.max(1, now - lastTRef.current);
      const dx = g.moveX - lastXRef.current;
      const v = (dx / dt) * 16.67; // px / frame
      velRef.current = Math.max(-18, Math.min(18, velRef.current * 0.55 + v * 0.45));
      lastXRef.current = g.moveX;
      lastTRef.current = now;
      const speedFs = Math.abs(velRef.current) * 60;
      const tx = 1 + Math.min(0.42, speedFs / 2200);
      const ty = 1 - (tx - 1) * 0.55;
      sxRef.current += (tx - sxRef.current) * 0.35;
      syRef.current += (ty - syRef.current) * 0.35;
      // 关键修复：把算好的速度形变写回原生 Animated 值（原来只算不用），全程原生驱动、不触发 JS 重渲染
      lensSX.setValue(sxRef.current);
      lensSY.setValue(syRef.current);
    },
    onPanResponderRelease: () => finishDrag(),
    onPanResponderTerminate: () => finishDrag(),
  }), [clampPos, finishDrag, lensSX, lensSY, lensX, nearestIdx]);

  const onBarLayout = useCallback((e: LayoutChangeEvent) => {
    const w = e.nativeEvent.layout.width;
    if (w <= 0) return;
    setBarW(w);
    const iw = (w - PAD * 2) / DOCK_ITEMS.length;
    itemWRef.current = iw;
    const target = tabRef.current * iw;
    posRef.current = target;
    pxRef.current = target;
    lensX.setValue(target);
    placedRef.current = true;
  }, [lensX]);

  // 顶部标签 / 底栏点击 / 拖动松手导致 tab 变化：镜片弹性吸附（点击带轻微拉长）
  const firstTabEffect = useRef(true);
  useEffect(() => {
    const iw = itemWRef.current;
    // 拖动刚松手的那一帧：若拖拽已经触发切页，只同步原生镜片位置，不再起第二套 spring 动画抢位
    if (iw <= 0 || draggingRef.current) return;
    lensX.stopAnimation();
    const target = tab * iw;
    posRef.current = target;
    pxRef.current = target;
    Animated.spring(lensX, {toValue: target, useNativeDriver: true, speed: 15, bounciness: 9}).start();
    if (firstTabEffect.current) {
      firstTabEffect.current = false;
      return;
    }
    Animated.sequence([
      Animated.timing(lensSX, {toValue: 1.22, duration: 120, easing: Easing.out(Easing.cubic), useNativeDriver: true}),
      Animated.spring(lensSX, {toValue: 1, useNativeDriver: true, speed: 14, bounciness: 8}),
    ]).start();
    Animated.sequence([
      Animated.timing(lensSY, {toValue: 0.88, duration: 120, easing: Easing.out(Easing.cubic), useNativeDriver: true}),
      Animated.spring(lensSY, {toValue: 1, useNativeDriver: true, speed: 14, bounciness: 8}),
    ]).start();
  }, [tab, barW, lensSX, lensSY, lensX]);

  const onItemPress = (i: number) => {
    if (i !== tabRef.current) tick(10);
    onChangeRef.current(i);
    if (i === tabRef.current) {
      // 点当前项：镜片保持在原位，不做切页
      setHoverIdx(null);
    }
  };

  const activeIdx = hover != null ? hover : tab;
  // 底栏磨砂玻璃保持 v25 原样不动；只强化上层白色镜片（清透玻璃遮罩）的对比度/亮边/柔影/高亮
  const inactiveColor = dark ? '#8FA6BD' : '#647B93';
  const barOverlay = dark ? 'rgba(16,30,46,.58)' : 'rgba(255,255,255,.50)';
  const barBorder = dark ? 'rgba(255,214,176,.30)' : 'rgba(255,255,255,.96)';
  const barTopHi = dark ? 'rgba(255,255,255,.20)' : 'rgba(255,255,255,.78)';
  const lensRim = dark ? 'rgba(0,0,0,.40)' : 'rgba(28,34,44,.14)';
  const lensTint = dark ? 'rgba(255,180,120,.14)' : 'rgba(255,255,255,.66)';
  const lensBorder = dark ? 'rgba(255,214,176,.46)' : '#FFFFFF';
  const lensTopHi = dark ? 'rgba(255,255,255,.38)' : '#FFFFFF';
  // 镜片标准档：纯白亮底 + 1px 白亮边 + 外侧中性暗轮廓托底 + 内高光 + 中性柔影
  const lensBg = dark ? 'rgba(66,92,120,.98)' : 'rgba(255,255,255,1)';

  useEffect(() => {
    ulStretch.stopAnimation();
    ulStretch.setValue(1);
    Animated.sequence([
      Animated.spring(ulStretch, {toValue: 1.9, useNativeDriver: true, speed: 26, bounciness: 4}),
      Animated.spring(ulStretch, {toValue: 1, useNativeDriver: true, speed: 20, bounciness: 12}),
    ]).start();
  }, [tab, ulStretch]);

  return (
    <View pointerEvents="box-none" style={s.root}>
      <View
        {...pan.panHandlers}
        onLayout={onBarLayout}
        style={[s.bar, {borderColor: barBorder}]}>
        <View pointerEvents="none" style={[StyleSheet.absoluteFill, s.barClip]}>
          {/* 性能：玻璃 Dock 用等价的静态半透明玻璃底替代实时 BlurView，避免整页推入时逐帧重算模糊 */}
          <View style={[StyleSheet.absoluteFill, {backgroundColor: dark ? 'rgba(16,30,46,.72)' : 'rgba(255,255,255,.74)'}]} />
          <View style={[StyleSheet.absoluteFill, {backgroundColor: barOverlay}]} />
          <View style={[s.barTopHi, {backgroundColor: barTopHi}]} />
        </View>

        {itemW > 0 ? (
          <Animated.View
            pointerEvents="none"
            style={[s.lens, {
              width: itemW,
              backgroundColor: lensBg,
              borderColor: lensBorder,
              transform: [{translateX: lensX}, {scaleX: lensSX}, {scaleY: lensSY}],
            }]}>
            {/* 静态亮玻璃镜片（原实时 BlurView）：保留白亮边、内高光与柔影 */}
            <View pointerEvents="none" style={[s.lensRim, {borderColor: lensRim}]} />
            <View pointerEvents="none" style={[s.lensShadow, {borderRadius: 20}]} />
            <View style={[StyleSheet.absoluteFill, s.lensRadius, {
              backgroundColor: dark ? 'rgba(54,78,104,.96)' : 'rgba(255,255,255,1)',
            }]} />
            <View style={[StyleSheet.absoluteFill, s.lensRadius, {
              backgroundColor: dark ? 'rgba(30,52,74,.84)' : 'rgba(255,255,255,.97)', opacity: 0.5,
            }]} />
            <View style={[StyleSheet.absoluteFill, s.lensRadius, {backgroundColor: lensTint, opacity: dark ? 1 : 0.25}]} />
            <View style={[s.lensTopHi, {backgroundColor: lensTopHi}]} />
            <View style={[s.lensEdgeLeft, {backgroundColor: dark ? 'rgba(255,255,255,.26)' : 'rgba(255,255,255,.6)'}]} />
          </Animated.View>
        ) : null}

        {itemW > 0 ? (
          <Animated.View pointerEvents="none" style={[s.ul, {
            transform: [{translateX: lensX}, {translateX: itemW / 2 - 18}, {scaleX: ulStretch}],
          }]} />
        ) : null}

        <View style={s.row}>
          {DOCK_ITEMS.map((it, i) => {
            const lit = i === activeIdx;
            return (
              <Pressable
                key={it.label}
                style={s.item}
                onPress={() => onItemPress(i)}
                hitSlop={{top: 6, bottom: 6}}>
                <Text style={[s.ico, {
                  color: lit ? ORANGE : inactiveColor,
                  fontSize: lit ? 19 : 17,
                  transform: [{scale: lit ? 1.22 : 1}],
                  textShadowColor: lit ? 'rgba(255,138,51,.55)' : 'transparent',
                  textShadowRadius: 8,
                }]}>{it.icon}</Text>
                <Text style={[s.label, {
                  color: lit ? ORANGE : inactiveColor,
                  fontWeight: lit ? '800' : '700',
                  textShadowColor: lit ? 'rgba(255,138,51,.42)' : 'transparent',
                  textShadowRadius: 6,
                }]}>{it.label}</Text>
              </Pressable>
            );
          })}
        </View>
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  root: {position: 'absolute', left: 16, right: 16, bottom: 14, height: 64, zIndex: 25},
  bar: {flex: 1, borderRadius: 25, borderWidth: 1, elevation: 10,
    shadowColor: '#0D2B52', shadowOpacity: 0.32, shadowRadius: 22, shadowOffset: {width: 0, height: 10}},
  barClip: {borderRadius: 25, overflow: 'hidden'},
  barTopHi: {position: 'absolute', top: 0, left: 12, right: 12, height: 1},
  lens: {position: 'absolute', left: PAD, top: 5, height: LENS_H, borderRadius: 20, borderWidth: 1, elevation: 0},
  lensRadius: {borderRadius: 20},
  lensRim: {position: 'absolute', left: -1, right: -1, top: -1, bottom: -1, borderRadius: 21, borderWidth: 1},
  lensShadow: {position: 'absolute', left: 2, right: 2, top: 1, bottom: -2,
    elevation: 7, shadowColor: '#101A2A', shadowOpacity: 0.34, shadowRadius: 12, shadowOffset: {width: 0, height: 7}},
  lensTopHi: {position: 'absolute', top: 0, left: 10, right: 10, height: 1},
  lensEdgeLeft: {position: 'absolute', top: 10, bottom: 10, left: 0, width: 1, borderRadius: 1},
  ul: {position: 'absolute', bottom: 3, left: PAD, width: 36, height: 3, borderRadius: 2, backgroundColor: '#FF7A1A'},
  row: {...StyleSheet.absoluteFillObject, flexDirection: 'row', alignItems: 'stretch'},
  item: {flex: 1, alignItems: 'center', justifyContent: 'center', paddingVertical: 4},
  ico: {fontWeight: '700', lineHeight: 22, includeFontPadding: false, textAlign: 'center'},
  label: {fontSize: 10, lineHeight: 14, marginTop: 1, includeFontPadding: false, letterSpacing: 0.3},
});
