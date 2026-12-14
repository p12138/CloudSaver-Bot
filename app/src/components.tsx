import React, {useRef} from 'react';
import {
  View, Text, TextInput, TouchableOpacity, Animated, StyleSheet, ActivityIndicator, ScrollView,
} from 'react-native';
import {useTheme} from './ThemeContext';

/** 按压回弹 + 阴影同步收缩：交互 1（压缩/阴影/回弹）、3（浮起） */
export function Press({children, onPress, disabled, style, activeOpacity = 1}: {
  children: React.ReactNode; onPress: () => void; disabled?: boolean;
  style?: any; activeOpacity?: number;
}) {
  const {theme: t} = useTheme();
  const v = useRef(new Animated.Value(0)).current;
  const animate = (to: number) => Animated.spring(v, {
    toValue: to, useNativeDriver: false, speed: 28, bounciness: 7,
  }).start();
  const scale = v.interpolate({inputRange: [0, 1], outputRange: [1, 0.955]});
  const shadowOpacity = v.interpolate({inputRange: [0, 1], outputRange: [t.dark ? 0.42 : 0.16, 0.08]});
  const elevation = v.interpolate({inputRange: [0, 1], outputRange: [8, 2]});
  return (
    <Animated.View style={[
      {
        transform: [{scale}],
        shadowColor: t.dark ? '#000' : '#102030',
        shadowOffset: {width: 0, height: t.dark ? 6 : 4},
        shadowOpacity, shadowRadius: 12, elevation,
        borderRadius: 8,
      },
      style,
    ]}>
      <TouchableOpacity
        disabled={disabled} activeOpacity={activeOpacity}
        onPress={onPress}
        onPressIn={() => animate(1)} onPressOut={() => animate(0)}>
        {children}
      </TouchableOpacity>
    </Animated.View>
  );
}

export function Screen({children, title, right, topInset = true, embedded = false}: {
  children: React.ReactNode; title?: string; right?: React.ReactNode; topInset?: boolean; embedded?: boolean;
}) {
  const {theme: t} = useTheme();
  // embedded: 作为分组子页使用，隐藏自带标题栏、去掉顶部留白（由分组容器统一处理）
  return (
    <View style={[s.screen, {backgroundColor: t.bg}, !embedded && topInset ? {paddingTop: 58} : null]}>
      {title && !embedded ? (
        <View style={[s.header, {borderBottomColor: t.line}]}>
          <Text style={[s.headerText, {color: t.text}]}>{title}</Text>
          {right}
        </View>
      ) : null}
      <ScrollView style={s.scroll} contentContainerStyle={s.scrollContent}>{children}</ScrollView>
    </View>
  );
}

/** 玻璃浮起卡片：交互 3 的容器基础 */
export function Card({children, onPress}: {children: React.ReactNode; onPress?: () => void}) {
  const {theme: t} = useTheme();
  const inner = <View style={[s.card, {backgroundColor: t.panel, borderColor: t.line}]}>{children}</View>;
  if (!onPress) return inner;
  return <Press onPress={onPress} style={{borderRadius: 12}}>{inner}</Press>;
}

export function Btn({title, onPress, kind = 'default', loading, disabled}: {
  title: string; onPress: () => void; kind?: 'default' | 'primary' | 'danger';
  loading?: boolean; disabled?: boolean;
}) {
  const {theme: t} = useTheme();
  const bg = kind === 'primary' ? t.accent : kind === 'danger' ? t.danger : 'transparent';
  const color = kind === 'default' ? t.textDim : t.onAccent;
  const border = kind === 'default' ? t.line : bg;
  return (
    <Press onPress={onPress} disabled={disabled || loading}
      style={{opacity: disabled ? 0.5 : 1, borderRadius: 10}}>
      <View style={[s.btn, {backgroundColor: bg, borderColor: border}]}>
        {loading ? <ActivityIndicator color={color} size="small" /> :
          <Text style={[s.btnText, {color}]}>{title}</Text>}
      </View>
    </Press>
  );
}

export function Field({label, value, onChange, placeholder, secure, multiline}: {
  label: string; value: string; onChange: (v: string) => void;
  placeholder?: string; secure?: boolean; multiline?: boolean;
}) {
  const {theme: t} = useTheme();
  return (
    <View style={s.field}>
      <Text style={[s.label, {color: t.muted}]}>{label}</Text>
      <TextInput
        style={[s.input, {backgroundColor: t.inputBg, color: t.text, borderColor: t.line}]}
        value={value} onChangeText={onChange} placeholder={placeholder}
        placeholderTextColor={t.muted} secureTextEntry={secure}
        multiline={multiline} numberOfLines={multiline ? 5 : 1}
        textAlignVertical={multiline ? 'top' : 'auto'}
        autoCapitalize="none" autoCorrect={false}
      />
    </View>
  );
}

export function Row({label, value}: {label: string; value: React.ReactNode}) {
  const {theme: t} = useTheme();
  return (
    <View style={s.row}>
      <Text style={[s.rowLabel, {color: t.muted}]}>{label}</Text>
      <View style={s.rowValue}>{typeof value === 'string' ?
        <Text style={{color: t.text, fontSize: 14}}>{value}</Text> : value}</View>
    </View>
  );
}

export function Notice({text, tone = 'info'}: {text: string; tone?: 'info' | 'err' | 'ok'}) {
  const {theme: t} = useTheme();
  const color = tone === 'err' ? t.danger : tone === 'ok' ? t.accent : t.textDim;
  return <Text style={[s.notice, {color, borderColor: tone === 'err' ? t.danger : t.line}]}>{text}</Text>;
}

/** 标签切换：交互 7（平滑滑动过渡）+ 交互 4（选中内容联动） */
export function Segmented({items, value, onChange}: {
  items: {key: string; label: string}[];
  value: string;
  onChange: (k: string) => void;
}) {
  const {theme: t} = useTheme();
  // RN 原生层只接受数值型 transform（百分比字符串会抛
  // "Value for translateX cannot be cast from String to double" 导致启动闪退）。
  // 用 onLayout 量容器实际宽度，按像素计算每项位移与指示条宽度。
  const [barWidth, setBarWidth] = React.useState(0);
  const idx = Math.max(0, items.findIndex(it => it.key === value));
  const slide = useRef(new Animated.Value(idx)).current;
  React.useEffect(() => {
    Animated.spring(slide, {toValue: idx, useNativeDriver: true, speed: 22, bounciness: 4}).start();
  }, [idx, slide]);
  const n = Math.max(1, items.length);
  const itemW = barWidth > 0 ? (barWidth - 6) / n : 0; // 容器左右各 3px padding
  const indicatorX = slide.interpolate({
    inputRange: items.map((_, i) => i),
    outputRange: items.map((_, i) => i * itemW),
  });
  return (
    <View onLayout={e => setBarWidth(e.nativeEvent.layout.width)}
      style={[s.segment, {backgroundColor: t.panel, borderColor: t.line}]}>
      <Animated.View style={[s.segIndicator, {
        backgroundColor: t.accent,
        width: itemW,
        transform: [{translateX: indicatorX}],
      }]} />
      {items.map(it => {
        const active = it.key === value;
        return (
          <Press key={it.key} onPress={() => onChange(it.key)} style={{flex: 1, borderRadius: 8}}>
            <View style={s.segItem}>
              <Text style={[s.segText, {color: active ? t.onAccent : t.muted}]}>{it.label}</Text>
            </View>
          </Press>
        );
      })}
    </View>
  );
}

const s = StyleSheet.create({
  segment: {flexDirection: 'row', borderWidth: 1, borderRadius: 10, padding: 3,
    marginHorizontal: 14, marginTop: 10, marginBottom: 4, position: 'relative', overflow: 'hidden'},
  segIndicator: {position: 'absolute', top: 3, bottom: 3, left: 3,
    borderRadius: 7, opacity: 0.92},
  segItem: {paddingVertical: 8, alignItems: 'center'},
  segText: {fontSize: 13, fontWeight: '700'},
  screen: {flex: 1},
  header: {flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    paddingHorizontal: 16, paddingVertical: 14, borderBottomWidth: 2},
  headerText: {fontSize: 18, fontWeight: '700', letterSpacing: 1},
  scroll: {flex: 1},
  scrollContent: {padding: 14, paddingBottom: 60},
  card: {borderWidth: 1, borderRadius: 12, padding: 14, marginBottom: 12},
  btn: {borderWidth: 1, borderRadius: 10, paddingVertical: 10, paddingHorizontal: 16,
    alignItems: 'center', justifyContent: 'center', minHeight: 44},
  btnText: {fontSize: 14, fontWeight: '700'},
  field: {marginBottom: 12},
  label: {fontSize: 12, marginBottom: 6, letterSpacing: 0.6},
  input: {borderWidth: 1, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 10, fontSize: 14},
  row: {flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', paddingVertical: 6},
  rowLabel: {fontSize: 13, minWidth: 90},
  rowValue: {flex: 1, alignItems: 'flex-end'},
  notice: {fontSize: 13, lineHeight: 20, borderLeftWidth: 3, paddingLeft: 10, marginVertical: 8},
});
