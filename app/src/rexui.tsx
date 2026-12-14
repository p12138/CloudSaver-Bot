import React, {useEffect, useRef} from 'react';
import {View, Text, Animated, Modal, TouchableOpacity, StyleSheet} from 'react-native';
import {useTheme} from './ThemeContext';

/** Rex 风格氛围背景：三层柔光 + 轻微呼吸，纯 View 实现，无新依赖。 */
export function RexAtmosphere({children, style}: {children: React.ReactNode; style?: any}) {
  const {theme: t} = useTheme();
  const y = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    const a = Animated.loop(Animated.sequence([
      Animated.timing(y, {toValue: 12, duration: 5200, useNativeDriver: true}),
      Animated.timing(y, {toValue: 0, duration: 5200, useNativeDriver: true}),
    ]));
    a.start();
    return () => a.stop();
  }, [y]);
  return (
    <View style={[s.atmosphere, {backgroundColor: t.bg}, style]}>
      <Animated.View pointerEvents="none" style={[s.blobA, {backgroundColor: t.glow, transform: [{translateY: y}]}]} />
      <View pointerEvents="none" style={[s.blobB, {backgroundColor: t.dark ? 'rgba(246,173,85,.10)' : 'rgba(201,116,31,.09)'}]} />
      <View pointerEvents="none" style={[s.grid, {borderColor: t.line}]} />
      {children}
    </View>
  );
}

/** Rex Plate 卡片：亮边 + 顶部导轨 + 内高光，不用 elevation 避免 Android 白块。 */
export function Plate({children, tone = 'accent', style, onPress}: {
  children: React.ReactNode; tone?: 'accent' | 'gold' | 'ok' | 'danger'; style?: any; onPress?: () => void;
}) {
  const {theme: t} = useTheme();
  const c = tone === 'gold' ? t.gold : tone === 'ok' ? t.ok : tone === 'danger' ? t.danger : t.accent;
  const inner = (
    <View style={[s.plate, {backgroundColor: t.panel, borderColor: t.glassBorder}, style]}>
      <View pointerEvents="none" style={[s.plateRail, {backgroundColor: c}]} />
      <View pointerEvents="none" style={[s.plateHi, {backgroundColor: t.hi}]} />
      {children}
    </View>
  );
  if (!onPress) return inner;
  return <TouchableOpacity activeOpacity={0.86} onPress={onPress}>{inner}</TouchableOpacity>;
}

/** 资源角标：Rex ResourceBadge 的轻量版。 */
export function SourceBadge({text, tone = 'accent'}: {text: string; tone?: 'accent' | 'gold' | 'ok' | 'danger'}) {
  const {theme: t} = useTheme();
  const c = tone === 'gold' ? t.gold : tone === 'ok' ? t.ok : tone === 'danger' ? t.danger : t.accent;
  return (
    <View style={[s.badge, {backgroundColor: c, borderColor: t.glassBorder}]}>
      <Text style={[s.badgeText, {color: t.onAccent}]} numberOfLines={1}>{text}</Text>
    </View>
  );
}

/** 底部 Toast：Rex BottomToastStack 的轻量版。 */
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
export function CloudLoader({label = '正在同步'}: {label?: string}) {
  const {theme: t} = useTheme();
  const p = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    const a = Animated.loop(Animated.timing(p, {toValue: 1, duration: 1100, useNativeDriver: true}));
    a.start();
    return () => a.stop();
  }, [p]);
  const scale = p.interpolate({inputRange: [0, 0.5, 1], outputRange: [1, 1.1, 1]});
  const opacity = p.interpolate({inputRange: [0, 0.5, 1], outputRange: [0.55, 1, 0.55]});
  return (
    <View style={s.loader}>
      <Animated.Text style={[s.cloud, {color: t.accent, opacity, transform: [{scale}]}]}>☁</Animated.Text>
      <Text style={[s.loaderText, {color: t.muted}]}>{label}</Text>
    </View>
  );
}

/** 轻量底部 Sheet：用于后续“更多操作”，当前先提供统一容器。 */
export function CompactSheet({visible, title, onClose, children}: {
  visible: boolean; title: string; onClose: () => void; children: React.ReactNode;
}) {
  const {theme: t} = useTheme();
  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      <TouchableOpacity activeOpacity={1} onPress={onClose} style={[s.sheetMask, {backgroundColor: t.dark ? 'rgba(0,0,0,.58)' : 'rgba(8,20,28,.38)'}]} />
      <View style={[s.sheet, {backgroundColor: t.panel, borderColor: t.glassBorder}]}>
        <View style={[s.sheetHandle, {backgroundColor: t.glassBorder}]} />
        <Text style={[s.sheetTitle, {color: t.text}]}>{title}</Text>
        {children}
      </View>
    </Modal>
  );
}

const s = StyleSheet.create({
  atmosphere: {flex: 1, overflow: 'hidden'},
  blobA: {position: 'absolute', top: -130, left: -90, width: 320, height: 320, borderRadius: 160, opacity: 0.55},
  blobB: {position: 'absolute', top: 160, right: -120, width: 280, height: 280, borderRadius: 140, opacity: 0.7},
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
  sheet: {position: 'absolute', left: 12, right: 12, bottom: 12, borderWidth: 1, borderRadius: 18, padding: 18, paddingBottom: 24},
  sheetHandle: {width: 42, height: 4, borderRadius: 2, alignSelf: 'center', marginBottom: 12},
  sheetTitle: {fontSize: 16, fontWeight: '800', marginBottom: 12},
});
