// GlassBottomBar.tsx —— 01 玻璃 Dock 材质底部操作栏（半透明玻璃镜片 + 毛玻璃 + 1px 白细亮边 + 柔影）
import React from 'react';
import {View, StyleSheet, StyleProp, ViewStyle} from 'react-native';
import {useTheme} from './ThemeContext';

// 纯白磨砂玻璃卡片（换回 v29 之前 t.panel 质感）：纯白半透明磨砂底 + 单层中性柔影，
// 无顶部白线、无灰描边；与纯白按钮遮罩靠柔影 + 微明度差拉开层次，不染色相。
export function glassLensStyle(dark: boolean): ViewStyle {
  return {
    backgroundColor: dark ? 'rgba(26,44,62,.86)' : 'rgba(255,255,255,.90)',
    borderWidth: 1,
    borderColor: 'transparent',
    borderRadius: 18,
    shadowColor: '#0D2B52',
    shadowOpacity: dark ? 0.38 : 0.22,
    shadowRadius: 12,
    shadowOffset: {width: 0, height: 5},
    elevation: 0,
  };
}

export default function GlassBottomBar({children, style}: {
  children: React.ReactNode; style?: StyleProp<ViewStyle>;
}) {
  const {theme: t} = useTheme();
  return (
    <View pointerEvents="box-none" style={[s.wrap, style]}>
      <View style={[s.bar, {borderColor: t.dark ? 'rgba(255,214,176,.30)' : 'rgba(255,255,255,.98)'}]}>
        {/* 性能：推入动画期间整页平移会带着 BlurView 每帧重算 RenderEffect（实测 16–20 帧掉帧），
            这里用等价半透明玻璃底 + 内高光 + 白细亮边替代，视觉几乎一致、零模糊开销 */}
        <View pointerEvents="none" style={[StyleSheet.absoluteFill, {backgroundColor: t.dark ? 'rgba(24,42,60,.82)' : 'rgba(255,255,255,.78)'}]} />
        <View pointerEvents="none" style={s.hi} />
        <View style={s.row}>{children}</View>
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  wrap: {position: 'absolute', left: 14, right: 14, bottom: 12, zIndex: 40},
  bar: {borderRadius: 25, borderWidth: 1, overflow: 'hidden',
    shadowColor: '#0D2B52', shadowOpacity: 0.30, shadowRadius: 20, shadowOffset: {width: 0, height: 10}},
  hi: {position: 'absolute', top: 0, left: 14, right: 14, height: 1, backgroundColor: 'rgba(255,255,255,.95)'},
  row: {flexDirection: 'row', alignItems: 'center', justifyContent: 'center', flexWrap: 'nowrap',
    paddingHorizontal: 8, paddingVertical: 8, gap: 6},
});
