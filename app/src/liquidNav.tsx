// liquidNav.tsx —— App 顶部导航栏：液态水滴指示器 + Skia 真折射（B 路线）
// 真折射原理：
//   1) RN 行正常渲染 3 个 tab（图标 TabIcon + 中文标签），用 makeImageFromView 快照成 SkImage；
//   2) 胶囊大小的 Canvas 比胶囊四周多留 PAD：先按当前位移把快照画进去（对齐原位置），
//      再在 Canvas 上挂 BackdropFilter + RuntimeShader（uniform shader image），
//      按胶囊圆角 SDF 对“已绘制的快照像素”做位移采样 + RGB 色散 + 玻璃染色/水润高光/亮环；
//      胶囊 SDF 外返回透明 → 露出下面正常的 RN 行。
//   3) 水滴移动/拉伸全部由 Reanimated 驱动：Canvas 位移用 Animated.View translateX，
//      快照 Image.x 用 derived shared value；Shader uniforms 全是静态数字（Canvas 局部坐标），
//      避免在 uniforms 里塞动态值。
import React, {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {
  PanResponder, Pressable, StyleSheet, Text, View,
  type LayoutChangeEvent,
} from 'react-native';
import {BlurView} from '@react-native-community/blur';
import {
  BackdropFilter, Canvas, Image as SkiaImage, RuntimeShader, Skia,
  makeImageFromView,
} from '@shopify/react-native-skia';
import Animated, {
  useAnimatedStyle, useDerivedValue, useSharedValue, withSpring,
} from 'react-native-reanimated';
import type {BottomTabBarProps} from '@react-navigation/bottom-tabs';
import {useTheme} from './ThemeContext';
import {useGlass} from './glass';

const BAR_H = 60;
const PILL_H = 44;
const PILL_Y = (BAR_H - PILL_H) / 2; // 8
const PAD = 18; // 画布四周留白：让边缘折射能采样到胶囊外的快照像素
const TAB_COUNT = 3;

/* 真折射 shader：p 为 Canvas 局部像素坐标；胶囊与画布相对位置固定 → uniforms 全静态 */
const REFRACT_SKSL = `
uniform shader image;
uniform float u_cx;
uniform float u_cy;
uniform float u_hw;
uniform float u_hh;
uniform float u_dark;

float sdRR(float2 p, float2 b, float r) {
  float2 q = abs(p) - b + r;
  return min(max(q.x, q.y), 0.0) + length(max(q, float2(0.0))) - r;
}

half4 main(float2 p) {
  float2 c = float2(u_cx, u_cy);
  float2 h = float2(u_hw, u_hh);
  float2 q = p - c;
  float r = h.y;
  float d = sdRR(q, h, r);
  if (d > 0.6) return half4(0.0); // 胶囊外透明，露出底层 RN 行
  float edgeW = max(4.0, min(13.0, h.y * 0.82));
  float depth = max(-d, 0.0);
  float rimT = clamp(1.0 - depth / edgeW, 0.0, 1.0);
  rimT = rimT * rimT * (3.0 - 2.0 * rimT);
  float2 grad = float2(
    sdRR(q + float2(1.0, 0.0), h, r) - d,
    sdRR(q + float2(0.0, 1.0), h, r) - d
  );
  float2 n = normalize(grad + float2(0.0001, 0.0001));
  float2 off = n * (13.0 * rimT);
  half4 cR = image.eval(p + off * 1.13);
  half4 cG = image.eval(p + off);
  half4 cB = image.eval(p + off * 0.87);
  half3 refr = half3(cR.r, cG.g, cB.b);
  half3 glass = mix(half3(0.98, 0.985, 1.0), half3(0.13, 0.14, 0.17), u_dark);
  half3 col = glass * 0.68 + refr * 1.10;
  float hy = (q.y + h.y) / (2.0 * h.y); // 0 顶 -> 1 底
  col += half3(0.30) * smoothstep(0.40, 0.0, hy) * mix(1.0, 0.5, u_dark);
  col += half3(0.14) * smoothstep(0.70, 1.0, hy) * (1.0 - rimT);
  float ring = clamp(1.0 - abs(d + 1.1) / 1.6, 0.0, 1.0);
  col += half3(0.22, 0.22, 0.24) * ring * mix(1.0, 0.55, u_dark);
  return half4(col, 0.98);
}
`;

type AnySkImage = NonNullable<Awaited<ReturnType<typeof makeImageFromView>>>;

export function LiquidTabBar({state, descriptors, navigation}: BottomTabBarProps) {
  const {theme: t} = useTheme();
  const {blur, mode} = useGlass();
  const [barW, setBarW] = useState(0);
  const [snapshot, setSnapshot] = useState<AnySkImage | null>(null);
  const rowRef = useRef<View>(null);
  const snapSeq = useRef(0);

  const routes = state.routes;
  const index = state.index;
  const tabW = barW > 0 ? barW / TAB_COUNT : 0;
  const pillW = tabW > 0 ? Math.max(56, tabW - 16) : 0;

  const refractEffect = useMemo(() => {
    try {
      return Skia.RuntimeEffect.Make(REFRACT_SKSL);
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

  // 快照 RN 行（图标 + 中文文字）→ SkImage 供折射采样
  const capture = useCallback(() => {
    if (barW <= 0 || !rowRef.current) return;
    const seq = ++snapSeq.current;
    setTimeout(() => {
      makeImageFromView(rowRef as any)
        .then((img: AnySkImage | null) => {
          if (img && seq === snapSeq.current) setSnapshot(img);
        })
        .catch(() => {});
    }, 60);
  }, [barW]);
  useEffect(() => {
    capture();
  }, [capture, index, t.dark, t.accent, t.text, t.muted]);

  const go = useCallback((i: number) => {
    const {tabW: tw, pillW: pw, index: cur} = geomRef.current;
    if (tw <= 0) return;
    const target = i * tw + (tw - pw) / 2;
    pillTarget.value = target;
    pillX.value = withSpring(target, {damping: 16, stiffness: 190, mass: 0.9});
    const route = routesRef.current[i];
    if (!route) return;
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
    },
    onPanResponderMove: (_e, g) => {
      const {tabW: tw, pillW: pw} = geomRef.current;
      if (tw <= 0) return;
      const min = (tw - pw) / 2;
      const max = (TAB_COUNT - 1) * tw + (tw - pw) / 2;
      pillX.value = Math.max(min, Math.min(max, dragStart.current + g.dx));
      dragVX.value = g.vx;
    },
    onPanResponderRelease: (_e, g) => {
      dragging.value = 0;
      dragVX.value = 0;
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
      go(nearestIndex(pillX.value));
    },
  })).current;

  const pillStyle = useAnimatedStyle(() => {
    const stretch = dragging.value
      ? Math.min(0.18, Math.abs(dragVX.value) * 0.085)
      : Math.min(0.18, Math.abs(pillX.value - pillTarget.value) / 240);
    return {
      transform: [
        {translateX: pillX.value - PAD},
        {scaleX: 1 + stretch},
        {scaleY: 1 - stretch * 0.5},
      ],
    };
  }, [pillX, pillTarget, dragVX, dragging]);

  // 快照在 Canvas 局部坐标里的 x：bar 坐标 → 随 pillX 反向移动
  const imgX = useDerivedValue(() => PAD - pillX.value);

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
      style={[s.bar, {borderColor: t.glassBorder}]}>
      <BlurView
        key={`${blur}-${mode}`}
        blurType={t.dark ? 'dark' : 'light'}
        blurAmount={blur}
        reducedTransparencyFallbackColor={t.dark ? 'rgba(16,14,11,0.92)' : 'rgba(255,255,255,0.92)'}
        style={StyleSheet.absoluteFill}
      />
      {mode === 'glass' && (
        <View pointerEvents="none" style={[StyleSheet.absoluteFill, {
          backgroundColor: t.dark ? 'rgba(16,14,11,1)' : 'rgba(255,255,255,1)',
          opacity: (blur / 25) * 0.22,
        }]} />
      )}

      {/* RN 行：图标+中文标签（正常渲染，同时作为折射快照源） */}
      <View ref={rowRef} collapsable={false} style={s.row}>
        {routes.map((route, i) => {
          const focused = i === index;
          const options = descriptors[route.key].options;
          const color = focused ? t.accent : (t.dark ? '#6E665C' : '#A8A199');
          const iconNode = options.tabBarIcon
            ? options.tabBarIcon({focused, color, size: 22})
            : null;
          return (
            <Pressable
              key={route.key}
              accessibilityRole="tab"
              accessibilityState={{selected: focused}}
              onPress={() => onTabPress(i, route, focused)}
              style={({pressed}) => [s.tab, pressed && {transform: [{scale: 0.93}]}]}>
              {iconNode}
              <Text style={[s.label, {color}, focused && {fontWeight: '700' as const}]}>
                {typeof options.title === 'string' ? options.title : route.name}
              </Text>
            </Pressable>
          );
        })}
      </View>

      {/* 水滴胶囊：移动 Canvas + 真折射（BackdropFilter/RuntimeShader） */}
      {barW > 0 && pillW > 0 && (
        <Animated.View
          pointerEvents="none"
          style={[s.pill, {top: PILL_Y - PAD, width: pillW + PAD * 2, height: PILL_H + PAD * 2}, pillStyle]}>
          {refractEffect ? (
            <Canvas style={{flex: 1}}>
              {snapshot && (
                <SkiaImage image={snapshot} x={imgX} y={PAD - PILL_Y}
                  width={barW} height={BAR_H} fit="fill" />
              )}
              <BackdropFilter filter={
                <RuntimeShader
                  source={refractEffect}
                  uniforms={{
                    u_cx: PAD + pillW / 2, u_cy: PAD + PILL_H / 2,
                    u_hw: pillW / 2, u_hh: PILL_H / 2,
                    u_dark: t.dark ? 1 : 0,
                  }}
                />
              } />
            </Canvas>
          ) : (
            <View pointerEvents="none" style={[StyleSheet.absoluteFill, s.pillFallback, {
              borderRadius: PILL_H / 2 + PAD,
              backgroundColor: t.dark ? 'rgba(255,255,255,0.10)' : 'rgba(43,39,35,0.08)',
              borderColor: t.glassBorder,
            }]} />
          )}
        </Animated.View>
      )}
    </View>
  );
}

const s = StyleSheet.create({
  bar: {
    position: 'absolute', top: 8, left: 12, right: 12, height: BAR_H,
    borderRadius: 18, borderWidth: 1, backgroundColor: 'transparent',
    overflow: 'hidden', elevation: 0, zIndex: 10,
    shadowColor: 'rgba(43,39,35,0.12)', shadowOpacity: 0.30, shadowRadius: 22,
  },
  row: {
    position: 'absolute', top: 0, left: 0, right: 0, bottom: 0,
    flexDirection: 'row', alignItems: 'stretch',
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
    position: 'absolute', left: 0, zIndex: 2,
  },
  pillFallback: {
    borderWidth: 1,
  },
});
