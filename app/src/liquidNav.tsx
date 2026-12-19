// liquidNav.tsx —— App 顶部导航栏：液态水滴胶囊指示器
// 设计要点（对齐 iOS 26/27 液态玻璃 Tab Bar 的做法）：
//   1) 胶囊是「透镜」：只在边缘一圈做折射亮环/高光，内部清透，不投外阴影；
//   2) 图标与文字永远是原生视图，压在玻璃胶囊之上 —— 保持清晰，不参与折射变形；
//   3) 胶囊用 Skia RoundedRect 路径 + 程序化玻璃 shader 填充（路径由 Skia 抗锯齿），
//      不再用 BackdropFilter / 行截图采样，避免边缘毛刺与文字错位/洗白；
//   4) 点击弹簧滑动，拖动跟手，速度驱动拉伸压扁，松手吸附 / 快甩切 tab。
import React, {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {
  PanResponder, Pressable, StyleSheet, Text, View,
  type LayoutChangeEvent,
} from 'react-native';
import {BlurView} from '@react-native-community/blur';
import {Canvas, RoundedRect, Shader, Skia} from '@shopify/react-native-skia';
import Animated, {
  useAnimatedStyle, useSharedValue, withSpring,
} from 'react-native-reanimated';
import type {BottomTabBarProps} from '@react-navigation/bottom-tabs';
import {useTheme} from './ThemeContext';
import {useGlass} from './glass';
import {tick} from './haptics';

const BAR_H = 60;
const PILL_H = 44;
const PILL_Y = (BAR_H - PILL_H) / 2; // 8
const TAB_COUNT = 3;

/* 程序化液态玻璃胶囊（清透版）：p 为胶囊局部坐标（0..u_w, 0..u_h）。
   - 对齐 iOS 26/27：不铺灰色底，主体近乎透明（透出背后模糊背景的色彩），
     靠顶部弧面反光 + 内缘折射亮环 + 细轮廓线 + 左上镜面高光点显形；
   - 外缘 0→1.4px 渐入防硬边毛刺；底部内缘只做轻微折暗表现厚度（不是外投影）；
   - 输出预乘 alpha，圆角路径由 Skia RoundedRect 原生抗锯齿裁切。 */
const GLASS_SKSL = `
uniform float u_w;
uniform float u_h;
uniform float u_dark;

float sdPill(float2 p, float2 h) {
  float r = h.y;
  float2 q = abs(p) - h + float2(r);
  return min(max(q.x, q.y), 0.0) + length(max(q, float2(0.0))) - r;
}

half4 main(float2 p) {
  float2 h = float2(u_w * 0.5, u_h * 0.5);
  float d = sdPill(p - h, h);
  float inner = max(-d, 0.0);
  float v = clamp(p.y / max(u_h, 1.0), 0.0, 1.0);
  float dark = clamp(u_dark, 0.0, 1.0);

  // 清透玻璃主体：亮白玻璃（浅色）/ 淡烟灰（深色），比栏底的淡冷灰玻璃更亮，形成层次
  half3 base = mix(half3(0.985, 0.99, 1.0), half3(0.42, 0.44, 0.48), dark);
  float a = mix(0.50, 0.28, dark);
  half3 col = base;

  // 顶部弧形镜面：上亮下透
  float sheen = 1.0 - smoothstep(0.0, 0.58, v);
  col += half3(1.0) * sheen * mix(0.30, 0.12, dark);
  a += sheen * mix(0.16, 0.06, dark);

  // 外缘渐入 guard（距边 0→1.4px）
  float guardIn = smoothstep(0.0, 1.4, inner);
  // 内缘折射亮环：贴内缘高亮白线
  float rim = (1.0 - smoothstep(0.5, 2.4, inner)) * guardIn;
  // 内晕光带：4→14px 柔和衰减
  float halo = (1.0 - smoothstep(4.0, 14.0, inner)) * smoothstep(1.0, 4.5, inner);
  col += half3(1.0) * rim * mix(0.60, 0.30, dark);
  col += half3(0.90, 0.95, 1.0) * halo * mix(0.06, 0.06, dark);
  a = mix(a, mix(0.92, 0.62, dark), rim);

  // 冷灰细轮廓线：浅色页面上勾出玻璃边界（非外投影）
  float hair = (1.0 - smoothstep(0.6, 1.6, inner)) * smoothstep(0.0, 0.35, inner);
  col = mix(col, half3(0.50, 0.54, 0.60), hair * mix(0.34, 0.0, dark));
  a = max(a, hair * mix(0.45, 0.0, dark));

  // 底部内缘：微暗 + 反光，表现玻璃厚度（内缘，不是外阴影）
  float bot = smoothstep(0.52, 1.0, v);
  float botRim = (1.0 - smoothstep(0.5, 2.6, inner)) * bot;
  col -= half3(0.10) * botRim * (1.0 - dark);
  col += half3(1.0) * botRim * dark * 0.18;

  // 左上镜面高光点
  float2 lp = float2(
    (p.x - u_w * 0.33) / max(u_w, 1.0),
    (p.y - u_h * 0.24) / max(u_h, 1.0)
  );
  float spec = exp(-(lp.x * lp.x * 18.0 + lp.y * lp.y * 10.0) * 4.0);
  col += half3(1.0) * spec * mix(0.40, 0.14, dark);
  a += spec * mix(0.12, 0.04, dark);

  col = clamp(col, 0.0, 1.0);
  a = clamp(a, 0.0, 1.0);
  return half4(col * a, a);
}
`;

export function LiquidTabBar({state, descriptors, navigation}: BottomTabBarProps) {
  const {theme: t} = useTheme();
  const {blur, mode} = useGlass();
  const [barW, setBarW] = useState(0);
  // 拖动胶囊经过某栏时实时点亮该栏文字（松手后回落到选中 index）
  const [hoverIndex, setHoverIndex] = useState<number | null>(null);

  const routes = state.routes;
  const index = state.index;
  const tabW = barW > 0 ? barW / TAB_COUNT : 0;
  const pillW = tabW > 0 ? Math.max(56, tabW - 16) : 0;

  const glassEffect = useMemo(() => {
    try {
      return Skia.RuntimeEffect.Make(GLASS_SKSL);
    } catch (e) {
      return null;
    }
  }, []);

  const pillX = useSharedValue(0);
  const pillTarget = useSharedValue(0);
  const dragVX = useSharedValue(0);
  const dragging = useSharedValue(0);
  const placed = useRef(false);
  const dragStart = useRef(0);
  const hoverRef = useRef(0);

  // PanResponder 闭包只建一次，用 ref 读最新布局/路由
  const geomRef = useRef({tabW: 0, pillW: 0, index: 0});
  geomRef.current = {tabW, pillW, index};
  const routesRef = useRef(routes);
  routesRef.current = routes;
  const navRef = useRef(navigation);
  navRef.current = navigation;

  const targetFor = useCallback((i: number, tw: number, pw: number) => {
    return i * tw + (tw - pw) / 2;
  }, []);

  // 选中 tab 变化 / 尺寸就绪：弹簧滑动到目标
  useEffect(() => {
    if (barW <= 0 || pillW <= 0) return;
    const target = targetFor(index, tabW, pillW);
    pillTarget.value = target;
    if (!placed.current) {
      placed.current = true;
      pillX.value = target;
      return;
    }
    pillX.value = withSpring(target, {damping: 16, stiffness: 190, mass: 0.9});
  }, [index, barW, tabW, pillW, targetFor, pillX, pillTarget]);

  const go = useCallback((i: number) => {
    const {tabW: tw, pillW: pw, index: cur} = geomRef.current;
    if (tw <= 0) return;
    const target = i * tw + (tw - pw) / 2;
    pillTarget.value = target;
    pillX.value = withSpring(target, {damping: 16, stiffness: 190, mass: 0.9});
    const route = routesRef.current[i];
    if (!route) return;
    if (i !== cur) tick(10);
    const ev = navRef.current.emit({type: 'tabPress', target: route.key, canPreventDefault: true});
    if (!ev.defaultPrevented && i !== cur) {
      (navRef.current as any).navigate(route.name);
    }
  }, [pillTarget, pillX]);

  const nearestIndex = (x: number) => {
    const {tabW: tw, pillW: pw} = geomRef.current;
    let best = 0, bd = Infinity;
    for (let i = 0; i < TAB_COUNT; i++) {
      const d = Math.abs(x - (i * tw + (tw - pw) / 2));
      if (d < bd) { bd = d; best = i; }
    }
    return best;
  };

  const pan = useRef(PanResponder.create({
    onStartShouldSetPanResponder: () => false,
    onMoveShouldSetPanResponderCapture: (_e, g) =>
      Math.abs(g.dx) > 8 && Math.abs(g.dx) > Math.abs(g.dy) * 1.2,
    onPanResponderTerminationRequest: () => false,
    onPanResponderGrant: () => {
      dragging.value = 1;
      dragStart.current = pillX.value;
      hoverRef.current = geomRef.current.index;
    },
    onPanResponderMove: (_e, g) => {
      const {tabW: tw, pillW: pw} = geomRef.current;
      if (tw <= 0) return;
      const min = (tw - pw) / 2;
      const max = (TAB_COUNT - 1) * tw + (tw - pw) / 2;
      pillX.value = Math.max(min, Math.min(max, dragStart.current + g.dx));
      dragVX.value = g.vx;
      // 拖动经过某个 tab 中心时轻震一下（类似 iOS 选择器的分段触感）
      const hover = nearestIndex(pillX.value);
      if (hover !== hoverRef.current) {
        hoverRef.current = hover;
        setHoverIndex(hover);
        tick(6);
      }
    },
    onPanResponderRelease: (_e, g) => {
      dragging.value = 0;
      dragVX.value = 0;
      setHoverIndex(null);
      const {index: cur} = geomRef.current;
      let pick = nearestIndex(pillX.value);
      if (Math.abs(g.vx) > 0.65 && pick === cur) {
        pick = Math.max(0, Math.min(TAB_COUNT - 1, pick + (g.vx > 0 ? 1 : -1)));
      }
      go(pick);
    },
    onPanResponderTerminate: () => {
      dragging.value = 0;
      dragVX.value = 0;
      setHoverIndex(null);
      go(nearestIndex(pillX.value));
    },
  })).current;

  const pillStyle = useAnimatedStyle(() => {
    const stretch = dragging.value
      ? Math.min(0.18, Math.abs(dragVX.value) * 0.085)
      : Math.min(0.18, Math.abs(pillX.value - pillTarget.value) / 240);
    return {
      transform: [
        {translateX: pillX.value},
        {scaleX: 1 + stretch},
        {scaleY: 1 - stretch * 0.5},
      ],
    };
  }, [pillX, pillTarget, dragVX, dragging]);

  const onTabPress = (i: number, route: (typeof routes)[number], focused: boolean) => {
    const ev = navRef.current.emit({type: 'tabPress', target: route.key, canPreventDefault: true});
    if (!ev.defaultPrevented && !focused) {
      (navRef.current as any).navigate(route.name);
    }
    if (!focused) {
      const target = targetFor(i, geomRef.current.tabW, geomRef.current.pillW);
      pillTarget.value = target;
      pillX.value = withSpring(target, {damping: 16, stiffness: 190, mass: 0.9});
    }
  };

  return (
    <View
      {...pan.panHandlers}
      onLayout={(e: LayoutChangeEvent) => setBarW(e.nativeEvent.layout.width)}
      style={[s.bar, {borderColor: t.dark ? 'rgba(255,255,255,0.20)' : 'rgba(90,96,104,0.20)'}]}>
      <BlurView
        key={`${blur}-${mode}`}
        blurType={t.dark ? 'dark' : 'light'}
        blurAmount={blur}
        reducedTransparencyFallbackColor={t.dark ? 'rgba(16,14,11,0.92)' : 'rgba(255,255,255,0.92)'}
        style={StyleSheet.absoluteFill}
      />
      {mode === 'glass' && (
        <View pointerEvents="none" style={[StyleSheet.absoluteFill, {
          backgroundColor: t.dark ? 'rgba(16,14,11,1)' : 'rgba(236,238,243,1)',
          opacity: (blur / 25) * (t.dark ? 0.58 : 0.80),
        }]} />
      )}
      <View pointerEvents="none" style={[s.barTopHi, {
        backgroundColor: t.dark ? 'rgba(255,255,255,0.22)' : 'rgba(255,255,255,0.92)',
      }]} />
      <View pointerEvents="none" style={[s.barBotShade, {
        backgroundColor: t.dark ? 'rgba(0,0,0,0.24)' : 'rgba(60,60,64,0.14)',
      }]} />

      {/* 水滴胶囊（玻璃层）在文字/图标下面：纯 Skia 路径 + shader，无外阴影 */}
      {barW > 0 && pillW > 0 && (
        <Animated.View
          pointerEvents="none"
          style={[s.pill, {top: PILL_Y, width: pillW, height: PILL_H}, pillStyle]}>
          {glassEffect ? (
            <Canvas style={StyleSheet.absoluteFill}>
              <RoundedRect x={0} y={0} width={pillW} height={PILL_H} r={PILL_H / 2}>
                <Shader
                  source={glassEffect}
                  uniforms={{u_w: pillW, u_h: PILL_H, u_dark: t.dark ? 1 : 0}}
                />
              </RoundedRect>
            </Canvas>
          ) : (
            <View pointerEvents="none" style={[StyleSheet.absoluteFill, s.pillFallback, {
              borderRadius: PILL_H / 2,
              backgroundColor: t.dark ? 'rgba(255,255,255,0.10)' : 'rgba(43,39,35,0.08)',
              borderColor: t.glassBorder,
            }]} />
          )}
        </Animated.View>
      )}

      {/* 原生图标 + 中文标签：永远在最上层，保持清晰不参与折射 */}
      <View style={s.row}>
        {routes.map((route, i) => {
          const focused = i === index;
          // 拖动时跟随 hover 栏，松手后回落到选中栏；点亮栏用主题成功绿
          const lit = hoverIndex !== null ? i === hoverIndex : focused;
          const options = descriptors[route.key].options;
          const color = lit ? t.ok : (t.dark ? '#6E665C' : '#A8A199');
          const iconNode = options.tabBarIcon
            ? options.tabBarIcon({focused: lit, color, size: 22})
            : null;
          return (
            <Pressable
              key={route.key}
              accessibilityRole="tab"
              accessibilityState={{selected: focused}}
              onPressIn={() => tick(8)}
              onPress={() => onTabPress(i, route, focused)}
              style={({pressed}) => [s.tab, pressed && {transform: [{scale: 0.93}]}]}>
              {iconNode}
              <Text style={[s.label, {color}, lit && {fontWeight: '700' as const}]}>
                {typeof options.title === 'string' ? options.title : route.name}
              </Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  bar: {
    position: 'absolute', top: 8, left: 12, right: 12, height: BAR_H,
    borderRadius: 18, borderWidth: 1, backgroundColor: 'transparent',
    overflow: 'hidden', elevation: 0, zIndex: 10,
  },
  barTopHi: {
    position: 'absolute', top: 0, left: 1, right: 1, height: 1,
  },
  barBotShade: {
    position: 'absolute', bottom: 0, left: 1, right: 1, height: 1,
  },
  row: {
    position: 'absolute', top: 0, left: 0, right: 0, bottom: 0,
    flexDirection: 'row', alignItems: 'stretch', zIndex: 2,
  },
  tab: {
    flex: 1, alignItems: 'center', justifyContent: 'center',
    paddingVertical: 6,
  },
  label: {
    marginTop: 3,
    fontSize: 11,
    fontWeight: '500' as const,
    includeFontPadding: false,
  },
  pill: {
    position: 'absolute', left: 0, zIndex: 1,
  },
  pillFallback: {
    borderWidth: 1,
  },
});
