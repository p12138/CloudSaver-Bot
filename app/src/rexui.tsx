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
      <View pointerEvents="none" style={[s.blobB, {backgroundColor: t.dark ? 'rgba(246,173,85,.04)' : 'rgba(201,116,31,.035)'}]} />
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

/** Rex 入口大卡片：图标色块 + 标题 + 描述，可选点击（1A 视觉，不动业务）。 */
export function FeatureCard({icon, title, desc, tone = 'accent', onPress}: {
  icon: string; title: string; desc?: string; tone?: 'accent' | 'gold' | 'ok'; onPress?: () => void;
}) {
  const {theme: t} = useTheme();
  const c = tone === 'gold' ? t.gold : tone === 'ok' ? t.ok : t.accent;
  const inner = (
    <View style={[s.feature, {backgroundColor: t.panel, borderColor: t.glassBorder}]}>
      <View pointerEvents="none" style={[s.featureGlow, {backgroundColor: c}]} />
      <View style={[s.featureIcon, {backgroundColor: t.ghost}]}>
        <Text style={[s.featureIconText, {color: c}]}>{icon}</Text>
      </View>
      <Text style={[s.featureTitle, {color: t.text}]}>{title}</Text>
      {desc ? <Text style={[s.featureDesc, {color: t.muted}]}>{desc}</Text> : null}
    </View>
  );
  if (!onPress) return inner;
  return <TouchableOpacity activeOpacity={0.85} onPress={onPress}>{inner}</TouchableOpacity>;
}

/** 数据分布柱状图：真实数据驱动（无造假），高度用 opacity 表达避免百分比 transform。 */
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
/** 门户大 Hero：eyebrow + 巨标题 + 状态胶囊 + 描述 + 下划线（L3 组件语言）。 */
export function DashboardHero({eyebrow, title, desc, chip}: {
  eyebrow?: string; title: string; desc?: string; chip?: string;
}) {
  const {theme: t} = useTheme();
  return (
    <View style={s.dashHero}>
      <View pointerEvents="none" style={[s.dashOrb, {backgroundColor: t.glow}]} />
      {eyebrow ? <Text style={[s.dashEyebrow, {color: t.accent}]}>{eyebrow.toUpperCase()}</Text> : null}
      <Text style={[s.dashTitle, {color: t.text}]}>{title}</Text>
      {chip ? <View style={[s.dashChip, {borderColor: t.accent, backgroundColor: t.ghost}]}>
        <View style={[s.dashChipDot, {backgroundColor: t.ok}]} />
        <Text style={[s.dashChipText, {color: t.accent}]}>{chip}</Text>
      </View> : null}
      {desc ? <Text style={[s.dashDesc, {color: t.textDim}]}>{desc}</Text> : null}
      <View style={[s.dashUnder, {backgroundColor: t.accent}]} />
    </View>
  );
}

/** 统计小卡：大数字 + 标签 + 副标题 + tone 导轨（真实数据驱动）。 */
export function MetricTile({label, value, sub, tone = 'accent'}: {
  label: string; value: string; sub?: string; tone?: 'accent' | 'gold' | 'ok';
}) {
  const {theme: t} = useTheme();
  const c = tone === 'gold' ? t.gold : tone === 'ok' ? t.ok : t.accent;
  return (
    <View style={[s.metric, {backgroundColor: t.panel, borderColor: t.glassBorder}]}>
      <View pointerEvents="none" style={[s.metricRail, {backgroundColor: c}]} />
      <Text style={[s.metricLabel, {color: t.muted}]}>{label}</Text>
      <Text style={[s.metricValue, {color: c}]}>{value}</Text>
      {sub ? <Text style={[s.metricSub, {color: t.muted}]}>{sub}</Text> : null}
    </View>
  );
}

/** 筛选标签：Rex SourceFilter 轻量版，点选反馈。 */
export function FilterChip({label, active, onPress}: {
  label: string; active?: boolean; onPress?: () => void;
}) {
  const {theme: t} = useTheme();
  const inner = (
    <View style={[s.chip, {
      backgroundColor: active ? t.accent : 'transparent',
      borderColor: active ? t.accent : t.glassBorder,
    }]}>
      <Text style={[s.chipText, {color: active ? t.onAccent : t.muted}]}>{label}</Text>
    </View>
  );
  if (!onPress) return inner;
  return <TouchableOpacity activeOpacity={0.8} onPress={onPress}>{inner}</TouchableOpacity>;
}

/** 细进度轨：宽度用 style width（百分比字符串仅用于 width，非 transform，安全）。 */
export function ProgressRail({value, tone = 'accent'}: {
  value: number; tone?: 'accent' | 'gold' | 'ok';
}) {
  const {theme: t} = useTheme();
  const c = tone === 'gold' ? t.gold : tone === 'ok' ? t.ok : t.accent;
  const pct = Math.max(0, Math.min(100, Math.round(value * 100)));
  return (
    <View style={[s.railTrack, {backgroundColor: t.ghost, borderColor: t.glassBorder}]}>
      <View style={[s.railFill, {backgroundColor: c, width: `${pct}%`}]} />
    </View>
  );
}
/** 统一空状态：图标 + 标题 + 描述，compact 用于区内占位。 */
export function EmptyState({icon = '◇', title, desc, compact = false}: {
  icon?: string; title: string; desc?: string; compact?: boolean;
}) {
  const {theme: t} = useTheme();
  return (
    <View style={[s.empty, compact && s.emptyCompact, {borderColor: t.glassBorder}]}>
      <View style={[s.emptyIcon, {backgroundColor: t.ghost}]}>
        <Text style={{fontSize: compact ? 20 : 28, color: t.accent}}>{icon}</Text>
      </View>
      <Text style={[s.emptyTitle, {color: t.text}]}>{title}</Text>
      {desc ? <Text style={[s.emptyDesc, {color: t.muted}]}>{desc}</Text> : null}
    </View>
  );
}

/** 列表首屏骨架屏：呼吸透明度动画（宽度百分比仅用于 width，非 transform，安全）。 */
export function Skeleton({rows = 3}: {rows?: number}) {
  const {theme: t} = useTheme();
  const p = useRef(new Animated.Value(0.35)).current;
  useEffect(() => {
    const a = Animated.loop(Animated.sequence([
      Animated.timing(p, {toValue: 1, duration: 700, useNativeDriver: true}),
      Animated.timing(p, {toValue: 0.35, duration: 700, useNativeDriver: true}),
    ]));
    a.start();
    return () => a.stop();
  }, [p]);
  return (
    <Animated.View style={{opacity: p}}>
      {Array.from({length: rows}).map((_, i) => (
        <View key={i} style={[s.skCard, {backgroundColor: t.panel, borderColor: t.glassBorder}]}>
          <View style={[s.skBar, {backgroundColor: t.overlay, width: '62%'}]} />
          <View style={[s.skBar, {backgroundColor: t.overlay, width: '88%'}]} />
          <View style={[s.skBar, {backgroundColor: t.overlay, width: '44%'}]} />
        </View>
      ))}
    </Animated.View>
  );
}
const s = StyleSheet.create({
  atmosphere: {flex: 1, overflow: 'hidden'},
  blobA: {position: 'absolute', top: -130, left: -90, width: 320, height: 320, borderRadius: 160, opacity: 0.30},
  blobB: {position: 'absolute', top: 160, right: -120, width: 280, height: 280, borderRadius: 140, opacity: 0.38},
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
  feature: {borderWidth: 1, borderRadius: 18, padding: 14, minHeight: 104, overflow: 'hidden', position: 'relative', flex: 1},
  featureGlow: {position: 'absolute', top: -30, right: -20, width: 90, height: 90, borderRadius: 45, opacity: 0.18},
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
  dashOrb: {position: 'absolute', top: -30, right: -20, width: 140, height: 140, borderRadius: 70, opacity: 0.28},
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
