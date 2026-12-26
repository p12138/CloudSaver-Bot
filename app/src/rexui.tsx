import React, {useEffect, useRef} from 'react';
import {View, Text, Animated, Modal, TouchableOpacity, StyleSheet, KeyboardAvoidingView, Platform, ScrollView, useWindowDimensions} from 'react-native';
import {useTheme} from './ThemeContext';
import {BlurView} from '@react-native-community/blur';
import {LiquidBackdrop} from './liquid';
import {tick} from './haptics';

/** Rex 风格氛围背景：三层柔光 + 轻微呼吸，纯 View 实现，无新依赖。 */
export function RexAtmosphere({children, style}: {children: React.ReactNode; style?: any}) {
  const {theme: t} = useTheme();
  return (
    <View style={[s.atmosphere, {backgroundColor: t.bg}, style]}>
      <LiquidBackdrop />
      <View pointerEvents="none" style={[s.grid, {borderColor: t.line}]} />
      {children}
    </View>
  );
}


export function Toast({text, tone = 'info', visible}: {text: string; tone?: 'info' | 'ok' | 'err'; visible: boolean}) {
  const {theme: t} = useTheme();
  if (!visible || !text) return null;
  const c = tone === 'err' ? t.danger : tone === 'ok' ? t.ok : t.accent;
  return (
    <View pointerEvents="none" style={[s.toast, {backgroundColor: t.panel, borderColor: c}]}>
      <View style={[s.toastDot, {backgroundColor: c}]} />
      <Text style={[s.toastText, {color: t.text}]} numberOfLines={2}>{text}</Text>
    </View>
  );
}

/** 原创云端小图标加载反馈：借用 Rex 的“呼吸感”，不复制 Dino。 */
export function CompactSheet({visible, title, onClose, children}: {
  visible: boolean; title: string; onClose: () => void; children: React.ReactNode;
}) {
  const {theme: t} = useTheme();
  const {height: winH} = useWindowDimensions();
  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      <KeyboardAvoidingView style={{flex: 1}} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
        <TouchableOpacity activeOpacity={1} onPress={onClose} style={[s.sheetMask, {backgroundColor: t.dark ? 'rgba(0,0,0,.58)' : 'rgba(8,20,28,.38)'}]} />
        <View style={[s.sheet, {borderColor: 'rgba(255,255,255,.95)'}]}>
          <BlurView style={[StyleSheet.absoluteFill, {borderRadius: 18}]} blurType={t.dark ? 'dark' : 'light'} blurAmount={26}
            reducedTransparencyFallbackColor={t.dark ? 'rgba(22,36,52,.72)' : 'rgba(255,255,255,.62)'} />
          <View pointerEvents="none" style={[StyleSheet.absoluteFill, {backgroundColor: t.dark ? 'rgba(22,36,52,.30)' : 'rgba(255,255,255,.30)', borderRadius: 18}]} />
          <View pointerEvents="none" style={s.sheetHi} />
          <View style={[s.sheetHandle, {backgroundColor: 'rgba(255,255,255,.75)'}]} />
          <Text style={[s.sheetTitle, {color: t.text}]}>{title}</Text>
          {/* 键盘避让：整个 Sheet 随键盘上移，内容可滚动；键盘弹起时输入框和保存按钮都不会被盖住 */}
          <ScrollView keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}
            style={{maxHeight: Math.max(160, winH * 0.5)}}>
            {children}
          </ScrollView>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

/** Rex 入口大卡片：图标色块 + 标题 + 描述，可选点击（1A 视觉，不动业务）。 */
export function HeatGrid({values, labels}: {values: number[]; labels?: string[]}) {
  const {theme: t} = useTheme();
  const max = Math.max(1, ...values);
  return (
    <View style={s.heatWrap}>
      {values.map((v, i) => {
        const ratio = Math.max(0, Math.min(1, v / max));
        return (
          <View key={i} style={s.heatCell}>
            <View style={[s.heatTrack, {backgroundColor: t.ghost, borderColor: t.glassBorder}]}>
              <View style={[s.heatBar, {backgroundColor: t.accent, opacity: v > 0 ? 0.35 + 0.65 * ratio : 0.12,
                height: 6 + Math.round(ratio * 30)}]} />
            </View>
            <Text style={[s.heatLabel, {color: t.muted}]} numberOfLines={1}>{labels?.[i] || ''}</Text>
          </View>
        );
      })}
    </View>
  );
}





const s = StyleSheet.create({
  atmosphere: {flex: 1, overflow: 'hidden'},
  grid: {position: 'absolute', top: 80, left: 18, right: 18, height: 1, borderTopWidth: 1, opacity: 0.35},
  plate: {borderWidth: 1, borderRadius: 14, padding: 16, marginBottom: 12, overflow: 'hidden'},
  plateRail: {position: 'absolute', left: 0, top: 12, bottom: 12, width: 3, borderRadius: 2, opacity: 0.9},
  plateHi: {position: 'absolute', top: 0, left: 0, right: 0, height: 1},
  badge: {minWidth: 28, height: 28, borderRadius: 8, borderWidth: 1, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 6},
  badgeText: {fontSize: 12, fontWeight: '800'},
  toast: {position: 'absolute', left: 18, right: 18, bottom: 24, minHeight: 46, borderRadius: 12,
    borderWidth: 1, flexDirection: 'row', alignItems: 'center', paddingHorizontal: 14, paddingVertical: 10, zIndex: 90},
  toastDot: {width: 6, height: 6, borderRadius: 3, marginRight: 10},
  toastText: {flex: 1, fontSize: 13, fontWeight: '600'},
  loader: {alignItems: 'center', justifyContent: 'center', paddingVertical: 18},
  cloud: {fontSize: 44, lineHeight: 52},
  loaderText: {fontSize: 12, marginTop: 4, letterSpacing: 1},
  sheetMask: {position: 'absolute', left: 0, top: 0, right: 0, bottom: 0},
  sheet: {position: 'absolute', left: 12, right: 12, bottom: 12, borderWidth: 1, borderRadius: 18, padding: 18, paddingBottom: 24, maxHeight: '88%', overflow: 'hidden', shadowColor: '#14325C', shadowOpacity: 0.24, shadowRadius: 26, shadowOffset: {width: 0, height: -8}},
  sheetHi: {position: 'absolute', top: 0, left: 16, right: 16, height: 1, backgroundColor: 'rgba(255,255,255,.96)'},
  sheetHandle: {width: 42, height: 4, borderRadius: 2, alignSelf: 'center', marginBottom: 12},
  sheetTitle: {fontSize: 16, fontWeight: '800', marginBottom: 12},
  feature: {borderWidth: 1, borderRadius: 18, padding: 14, minHeight: 104, overflow: 'hidden', position: 'relative', flex: 1},
  featureIcon: {width: 40, height: 40, borderRadius: 12, alignItems: 'center', justifyContent: 'center', marginBottom: 10},
  featureIconText: {fontSize: 22, fontWeight: '700'},
  featureTitle: {fontSize: 15, fontWeight: '800'},
  featureDesc: {fontSize: 11, marginTop: 4, lineHeight: 16},
  heatWrap: {flexDirection: 'row', alignItems: 'flex-end', justifyContent: 'space-between', minHeight: 76},
  heatCell: {flex: 1, alignItems: 'center', marginHorizontal: 1},
  heatTrack: {width: 20, height: 46, borderRadius: 6, borderWidth: 1, justifyContent: 'flex-end', overflow: 'hidden'},
  heatBar: {width: 20, borderRadius: 5},
  heatLabel: {fontSize: 9, marginTop: 6, textAlign: 'center'},
  dashHero: {position: 'relative', paddingTop: 8, marginBottom: 18, minHeight: 132},
  dashEyebrow: {fontSize: 11, fontWeight: '800', letterSpacing: 3},
  dashTitle: {fontSize: 36, fontWeight: '900', marginTop: 4},
  dashChip: {alignSelf: 'flex-start', flexDirection: 'row', alignItems: 'center', borderWidth: 1, borderRadius: 16, paddingHorizontal: 10, paddingVertical: 4, marginTop: 10},
  dashChipDot: {width: 6, height: 6, borderRadius: 3, marginRight: 6},
  dashChipText: {fontSize: 11, fontWeight: '700'},
  dashDesc: {fontSize: 13, lineHeight: 19, marginTop: 10, maxWidth: '92%'},
  dashUnder: {width: 46, height: 3, borderRadius: 2, marginTop: 14},
  metric: {borderWidth: 1, borderRadius: 14, padding: 14, overflow: 'hidden', position: 'relative'},
  metricRail: {position: 'absolute', left: 0, top: 10, bottom: 10, width: 3, borderRadius: 2},
  metricLabel: {fontSize: 11, fontWeight: '700'},
  metricValue: {fontSize: 26, fontWeight: '900', marginTop: 6},
  metricSub: {fontSize: 10, marginTop: 2},
  chip: {borderWidth: 1, borderRadius: 16, paddingHorizontal: 11, paddingVertical: 6, marginRight: 8},
  chipText: {fontSize: 12, fontWeight: '700'},
  railTrack: {height: 8, borderRadius: 4, borderWidth: 1, overflow: 'hidden'},
  railFill: {height: 8, borderRadius: 4},
  empty: {borderWidth: 1, borderRadius: 16, padding: 22, alignItems: 'center', marginBottom: 12},
  emptyCompact: {padding: 14},
  emptyIcon: {width: 52, height: 52, borderRadius: 14, alignItems: 'center', justifyContent: 'center', marginBottom: 10},
  emptyTitle: {fontSize: 14, fontWeight: '800'},
  emptyDesc: {fontSize: 12, marginTop: 6, textAlign: 'center', lineHeight: 18},
  skCard: {borderWidth: 1, borderRadius: 14, padding: 16, marginBottom: 10},
  skBar: {height: 10, borderRadius: 5, marginBottom: 9},
});
