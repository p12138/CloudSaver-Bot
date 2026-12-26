// liquid.tsx —— iOS27 液态玻璃（Skia SkSL 真折射）
// 架构：全屏程序化光斑背景 + 每张玻璃卡局部 Canvas 内 SkSL displacement 折射。
// Skia backdrop 只能折射同 canvas 内容，故光斑在 shader 内以同相位重现，
// 对 rounded-rect 边缘做像素级位移扭曲 + RGB 色散 + 高光，实现真折射观感。
import React, {createContext, useContext, useState} from 'react';
import {View, StyleSheet, Image} from 'react-native';
import {Canvas, Fill, Circle, RadialGradient, Shader, Skia, vec} from '@shopify/react-native-skia';
import {useSharedValue, type SharedValue} from 'react-native-reanimated';
import {useTheme} from './ThemeContext';

/* ============================ 时间单例 ============================ */
const TimeCtx = createContext<SharedValue<number> | null>(null);

/** 菜单浮层打开期间暂停液态背景时钟：避免全屏光斑每帧重绘拖慢菜单动画与模糊层。 */
let pauseLiquidImpl: ((paused: boolean) => void) | null = null;
export function setLiquidPaused(paused: boolean) {
  if (pauseLiquidImpl) pauseLiquidImpl(paused);
}

/** 顶层挂一次：全局时钟。
 *  性能修复（全局掉帧）：极光背景已改为静态一次性绘制，不再每帧累加时钟；
 *  保留 useSharedValue(0) 供旧调用点兼容，停顿帧回调，空闲时 UI 线程零工作。 */
export function LiquidProvider({children}: {children: React.ReactNode}) {
  const time = useSharedValue(0);
  pauseLiquidImpl = (_p: boolean) => {};
  return <TimeCtx.Provider value={time}>{children}</TimeCtx.Provider>;
}

/* ============================ SkSL 折射着色器 ============================ */
const GLASS_SKSL = `
uniform float2 u_size;
uniform float u_time;
uniform float u_dark;
uniform float u_radius;

float sdRoundRect(float2 p, float2 b, float r) {
  float2 q = abs(p) - b + r;
  return min(max(q.x, q.y), 0.0) + length(max(q, float2(0.0))) - r;
}

half3 field(float2 uv) {
  half3 c = half3(0.0);
  float2 c1 = float2(0.18 + 0.06*sin(u_time*0.31), 0.22 + 0.05*cos(u_time*0.24));
  float d1 = length(uv - c1) / 0.42;
  c += half3(0.12,0.68,0.92) * exp(-d1*d1*2.0);
  float2 c2 = float2(0.82 + 0.05*cos(u_time*0.27), 0.30 + 0.06*sin(u_time*0.21));
  float d2 = length(uv - c2) / 0.46;
  c += half3(0.29,0.49,1.00) * exp(-d2*d2*2.0);
  float2 c3 = float2(0.50 + 0.07*sin(u_time*0.19), 0.88 + 0.04*cos(u_time*0.29));
  float d3 = length(uv - c3) / 0.40;
  c += half3(0.27,0.85,0.78) * exp(-d3*d3*2.0);
  return c;
}

half4 main(float2 p) {
  float2 h = u_size * 0.5;
  float2 q = p - h;
  float2 b = h - float2(7.0);
  float r = u_radius;
  float dist = sdRoundRect(q, b, r);
  if (dist > 1.0) return half4(0.0);
  float edge = clamp((dist + 42.0) / 42.0, 0.0, 1.0);
  float2 n = normalize(float2(
    sdRoundRect(q + float2(1.0,0.0), b, r) - dist,
    sdRoundRect(q + float2(0.0,1.0), b, r) - dist
  ) + float2(0.0001,0.0001));
  float2 uv = p / u_size;
  float bend = edge * edge * 0.030;
  float2 duv = -n * bend;
  half3 fR = field(uv + duv*1.15);
  half3 fG = field(uv + duv);
  half3 fB = field(uv + duv*0.85);
  half3 refr = half3(fR.r, fG.g, fB.b);
  half3 base = mix(half3(0.96,0.97,0.99), half3(0.08,0.09,0.13), u_dark);
  half3 col = base*0.88 + refr*0.42;
  float sheen = abs(n.y) * edge * 0.55;
  col += half3(sheen) * mix(1.0, 0.6, u_dark);
  float rim = clamp(1.0 - abs(dist)/7.0, 0.0, 1.0);
  col += half3(rim*0.28);
  float alpha = clamp(-dist, 0.0, 1.0);
  alpha = max(alpha, rim*0.9);
  return half4(col*alpha, alpha);
}
`;

/* ============================ 全屏光斑背景 ============================ */
const ORB_HEX = ['#FFB160', '#FF9D5C', '#FFD29C', '#FFAE78', '#FF8A52', '#FFE0BF'];
const ORBS = [
  {x: 0.18, y: 0.24, r: 0.34, sx: 0.31, sy: 0.24},
  {x: 0.84, y: 0.32, r: 0.36, sx: 0.27, sy: 0.21},
  {x: 0.50, y: 0.86, r: 0.32, sx: 0.19, sy: 0.29},
  {x: 0.10, y: 0.72, r: 0.30, sx: 0.23, sy: 0.18},
  {x: 0.90, y: 0.80, r: 0.28, sx: 0.17, sy: 0.26},
  {x: 0.52, y: 0.10, r: 0.26, sx: 0.29, sy: 0.15},
];

function rgba(hex: string, a: number) {
  const h = hex.replace('#', '');
  const r = parseInt(h.slice(0, 2), 16);
  const g = parseInt(h.slice(2, 4), 16);
  const b = parseInt(h.slice(4, 6), 16);
  return `rgba(${r},${g},${b},${a})`;
}

function Orb({cx, cy, rad, color, dark, phase}: {
  cx: number; cy: number; rad: number; color: string; dark: boolean; phase: number;
}) {
  // 静态光斑（原来每帧 sin/cos 漂移重绘全屏 Skia，是主屏静置 65% 掉帧的根因）
  const dx = cx + Math.sin(phase) * 26;
  const dy = cy + Math.cos(phase * 1.3) * 22;
  const alpha = dark ? 0.30 : 0.40;
  return (
    <Circle cx={dx} cy={dy} r={rad} opacity={1} blendMode={dark ? 'screen' : 'srcOver'}>
      <RadialGradient
        c={vec(0, 0)}
        r={rad}
        colors={[rgba(color, alpha), rgba(color, alpha * 0.55), rgba(color, 0)]}
        positions={[0, 0.5, 1]}
      />
    </Circle>
  );
}

/** 全屏液态光斑背景：铺在页面最底层，所有页面共用一套相位。 */
export function LiquidBackdrop() {
  const {theme: t} = useTheme();
  // 静态极光背景图（原 Skia 全屏 Canvas 每次挂载首绘 + 每帧重绘是全局掉帧主因）。
  // 图由原 ORBS 同位置同色同透明度预渲染为 JPEG，带暖橙极光，零运行时绘制开销。
  return (
    <View pointerEvents="none" style={[StyleSheet.absoluteFill, {backgroundColor: t.bg}]}>
      <Image
        source={t.dark ? require('./assets/aurora-bg-night.jpg') : require('./assets/aurora-bg-day.jpg')}
        style={StyleSheet.absoluteFill}
        resizeMode="cover"
        fadeDuration={0}
      />
    </View>
  );
}

/* ============================ 玻璃卡片折射面 ============================ */
// 着色器编译很贵：全 App 只编译一次复用（原来每个 Card 实例挂载都 Skia.RuntimeEffect.Make 一遍，切页时多卡同挂会卡顿）。
let glassEffectCache: ReturnType<typeof Skia.RuntimeEffect.Make> | null | undefined;
function getGlassEffect() {
  if (glassEffectCache === undefined) {
    try {
      glassEffectCache = Skia.RuntimeEffect.Make(GLASS_SKSL) ?? null;
    } catch (_) {
      glassEffectCache = null;
    }
  }
  return glassEffectCache;
}

/** 卡片内局部 Skia Canvas：shader 重现同相位光斑并做边缘 displacement 折射。
 *  作为卡片背景层（absoluteFill），原生 children 浮在其上。shader 编译失败自动降级为 null。 */
export function LiquidGlassFill({radius = 14}: {radius?: number}) {
  const {theme: t} = useTheme();
  const [size, setSize] = useState({w: 0, h: 0});
  const effect = getGlassEffect();
  if (!effect || size.w <= 0) return null;
  return (
    <View
      pointerEvents="none"
      style={StyleSheet.absoluteFill}
      onLayout={e => setSize({w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height})}>
      <Canvas style={StyleSheet.absoluteFill}>
        <Shader
          source={effect}
          uniforms={{
            u_size: [size.w, size.h],
            u_time: 0,
            u_dark: t.dark ? 1 : 0,
            u_radius: radius,
          } as any}
        />
      </Canvas>
    </View>
  );
}
