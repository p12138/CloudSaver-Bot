import React from 'react';
import {
  View, Text, TextInput, TouchableOpacity, StyleSheet, ActivityIndicator, ScrollView,
} from 'react-native';
import {useTheme} from './ThemeContext';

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

export function Card({children}: {children: React.ReactNode}) {
  const {theme: t} = useTheme();
  return <View style={[s.card, {backgroundColor: t.panel, borderColor: t.line}]}>{children}</View>;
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
    <TouchableOpacity
      disabled={disabled || loading}
      onPress={onPress}
      style={[s.btn, {backgroundColor: bg, borderColor: border, opacity: disabled ? 0.5 : 1}]}>
      {loading ? <ActivityIndicator color={color} size="small" /> :
        <Text style={[s.btnText, {color}]}>{title}</Text>}
    </TouchableOpacity>
  );
}

export function Field({label, value, onChange, placeholder, secure, multiline}: {
  label: string; value: string; onChange: (v: string) => void;
  placeholder?: string; secure?: boolean; multiline?: boolean;
}) {
  const {theme: t} = useTheme();
  return (
    <View style={s.field}>
      <Text style={[s.label, {color: t.textDim}]}>{label}</Text>
      <TextInput
        style={[s.input, {backgroundColor: t.inputBg, color: t.text, borderColor: t.line}]}
        value={value} onChangeText={onChange} placeholder={placeholder}
        placeholderTextColor={t.muted} secureTextEntry={secure}
        multiline={multiline} numberOfLines={multiline ? 4 : 1}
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
  const color = tone === 'err' ? t.danger : tone === 'ok' ? t.gold : t.textDim;
  return <Text style={[s.notice, {color, borderColor: t.line}]}>{text}</Text>;
}

export function Segmented({items, value, onChange}: {
  items: {key: string; label: string}[];
  value: string;
  onChange: (k: string) => void;
}) {
  const {theme: t} = useTheme();
  return (
    <View style={[s.segment, {backgroundColor: t.panel, borderColor: t.line}]}>
      {items.map(it => {
        const active = it.key === value;
        return (
          <TouchableOpacity key={it.key} onPress={() => onChange(it.key)}
            style={[s.segItem, active ? {backgroundColor: t.accent} : null]}>
            <Text style={[s.segText, {color: active ? t.onAccent : t.muted}]}>{it.label}</Text>
          </TouchableOpacity>
        );
      })}
    </View>
  );
}

const s = StyleSheet.create({
  segment: {flexDirection: 'row', borderWidth: 1, borderRadius: 8, padding: 3,
    marginHorizontal: 14, marginTop: 10, marginBottom: 4},
  segItem: {flex: 1, paddingVertical: 8, borderRadius: 6, alignItems: 'center'},
  segText: {fontSize: 13, fontWeight: '700'},
  screen: {flex: 1},
  header: {flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    paddingHorizontal: 16, paddingVertical: 14, borderBottomWidth: 2},
  headerText: {fontSize: 18, fontWeight: '700', letterSpacing: 1},
  scroll: {flex: 1},
  scrollContent: {padding: 14, paddingBottom: 60},
  card: {borderWidth: 1, borderRadius: 6, padding: 14, marginBottom: 12},
  btn: {borderWidth: 1, borderRadius: 6, paddingVertical: 10, paddingHorizontal: 16,
    alignItems: 'center', justifyContent: 'center', marginRight: 8, minHeight: 42},
  btnText: {fontSize: 14, fontWeight: '600'},
  field: {marginBottom: 12},
  label: {fontSize: 13, marginBottom: 6},
  input: {borderWidth: 1, borderRadius: 6, paddingHorizontal: 12, paddingVertical: 10, fontSize: 14},
  row: {flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', paddingVertical: 6},
  rowLabel: {fontSize: 13, minWidth: 90},
  rowValue: {flex: 1, alignItems: 'flex-end'},
  notice: {fontSize: 13, lineHeight: 20, borderLeftWidth: 3, paddingLeft: 10, marginVertical: 8},
});
