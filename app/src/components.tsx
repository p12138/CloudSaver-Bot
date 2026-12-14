import React, {useRef, useEffect, useState} from 'react';
import {
  View, Text, TextInput, TouchableOpacity, Animated, StyleSheet, ActivityIndicator, ScrollView,
} from 'react-native';
import {useTheme} from './ThemeContext';

/** 按压回弹 + 阴影同步收缩 + 按压光晕（交互 1/2/3）。
 *  注意：transform 只能用数值，百分比字符串会在原生层抛错导致闪退。 */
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
  const halo = v.interpolate({inputRange: [0, 1], outputRange: [0, t.dark ? 0.18 : 0.1]});
  return (
    <Animated.View style={[
      {
        transform: [{scale}],
        shadowColor: t.dark ? '#000' : '#102030',
        shadowOffset: {width: 0, height: t.dark ? 6 : 4},
        shadowOpacity, shadowRadius: 12, elevation,
        borderRadius: 12, overflow: 'hidden',
      },
      style,
    ]}>
      <TouchableOpacity
        disabled={disabled} activeOpacity={activeOpacity}
        onPress={onPress}
        onPressIn={() => animate(1)} onPressOut={() => animate(0)}>
        <Animated.View style={[StyleSheet.absoluteFillObject, {
          backgroundColor: t.accent, opacity: halo, pointerEvents: 'none',
        }]} />
        {children}
      </TouchableOpacity>
    </Animated.View>
  );
}

/** 页面容器：深海渐变底（两层模拟）+ 顶部环境光 */
export function Screen({children, title, right, topInset = true, embedded = false}: {
  children: React.ReactNode; title?: string; right?: React.ReactNode; topInset?: boolean; embedded?: boolean;
}) {
  const {theme: t} = useTheme();
  return (
    <View style={[s.screen, {backgroundColor: t.bg}]}>
      <View pointerEvents="none" style={[s.ambient, {backgroundColor: t.glow}]} />
      {title && !embedded ? (
        <View style={[s.header, {borderBottomColor: t.line, backgroundColor: t.bg2}]}>
          <Text style={[s.headerText, {color: t.text}]}>{title}</Text>
          {right}
        </View>
      ) : null}
      <ScrollView style={s.scroll} contentContainerStyle={[
        s.scrollContent, !embedded && topInset ? {paddingTop: 72} : null,
      ]}>{children}</ScrollView>
    </View>
  );
}

/** 面板头：eyebrow + 标题 + 描述 */
export function PanelHead({eyebrow, title, desc}: {eyebrow?: string; title: string; desc?: string}) {
  const {theme: t} = useTheme();
  return (
    <View style={s.panelHead}>
      {eyebrow ? <Text style={[s.eyebrow, {color: t.accent}]}>{eyebrow.toUpperCase()}</Text> : null}
      <Text style={[s.panelTitle, {color: t.text}]}>{title}</Text>
      {desc ? <Text style={[s.panelDesc, {color: t.muted}]}>{desc}</Text> : null}
    </View>
  );
}

/** 分区标题：右侧带渐隐分隔线 */
export function SectionTitle({children}: {children: React.ReactNode}) {
  const {theme: t} = useTheme();
  return (
    <View style={s.sectionTitle}>
      <Text style={[s.sectionLabel, {color: t.muted}]}>{children}</Text>
      <View style={[s.sectionLine, {backgroundColor: t.line}]} />
    </View>
  );
}

/** 玻璃卡片：半透明面板 + 亮边框 + 内高光 + 发光阴影（交互 3） */
export function Card({children, onPress, glow}: {
  children: React.ReactNode; onPress?: () => void; glow?: boolean;
}) {
  const {theme: t} = useTheme();
  const inner = (
    <View style={[
      s.card,
      {
        backgroundColor: t.panel,
        borderColor: glow ? t.accent : t.glassBorder,
        shadowColor: glow ? t.accent : (t.dark ? '#000' : '#1b2b3a'),
        shadowOpacity: glow ? 0.34 : (t.dark ? 0.5 : 0.12),
        shadowRadius: glow ? 18 : 12,
        elevation: glow ? 10 : 6,
      },
    ]}>
      <View pointerEvents="none" style={[s.cardHi, {backgroundColor: t.hi}]} />
      {children}
    </View>
  );
  if (!onPress) return inner;
  return <Press onPress={onPress} style={{borderRadius: 14}}>{inner}</Press>;
}

/** 数据卡：大数字 + 小标签 */
export function StatCard({label, sub, value, unit, tone = 'accent'}: {
  label: string; sub?: string; value: string; unit?: string; tone?: 'accent' | 'gold' | 'ok';
}) {
  const {theme: t} = useTheme();
  const color = tone === 'gold' ? t.gold : tone === 'ok' ? t.ok : t.accent;
  return (
    <Card>
      <Text style={[s.statLabel, {color: t.text}]}>{label}</Text>
      {sub ? <Text style={[s.statSub, {color: t.muted}]}>{sub}</Text> : null}
      <Text style={[s.statNum, {color}]}>{value}{unit ? <Text style={s.statUnit}> {unit}</Text> : null}</Text>
    </Card>
  );
}

export function Btn({title, onPress, kind = 'default', loading, disabled}: {
  title: string; onPress: () => void; kind?: 'default' | 'primary' | 'danger' | 'glass' | 'amber';
  loading?: boolean; disabled?: boolean;
}) {
  const {theme: t} = useTheme();
  const primary = kind === 'primary';
  const danger = kind === 'danger';
  const glass = kind === 'glass';
  const amber = kind === 'amber';
  const bg = primary ? t.accent : danger ? t.danger : glass ? (t.dark ? 'rgba(79,209,197,.14)' : 'rgba(14,156,143,.10)') : amber ? (t.dark ? 'rgba(246,173,85,.16)' : 'rgba(217,130,43,.12)') : t.ghost;
  const color = primary || danger ? t.onAccent : glass ? t.accent : amber ? t.gold : t.textDim;
  const border = primary ? t.accent : danger ? t.danger : glass ? (t.dark ? 'rgba(79,209,197,.4)' : 'rgba(14,156,143,.35)') : amber ? t.gold : t.glassBorder;
  return (
    <Press onPress={onPress} disabled={disabled || loading}
      style={{opacity: disabled ? 0.5 : 1, borderRadius: 11}}>
      <View style={[s.btn, {backgroundColor: bg, borderColor: border,
        shadowColor: primary || glass ? t.accent : 'transparent',
        shadowOpacity: primary || glass ? 0.3 : 0, shadowRadius: 12, elevation: primary ? 8 : 0}]}>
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
      <Text style={[s.label, {color: t.muted}]}>{label.toUpperCase()}</Text>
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
  const color = tone === 'err' ? t.danger : tone === 'ok' ? t.ok : t.textDim;
  return <Text style={[s.notice, {color, borderColor: tone === 'err' ? t.danger : t.line, backgroundColor: t.panel}]}>{text}</Text>;
}

/** 标签切换：平滑滑动 + 选中发光（交互 7），transform 数值化 */
export function Segmented({items, value, onChange}: {
  items: {key: string; label: string}[];
  value: string;
  onChange: (k: string) => void;
}) {
  const {theme: t} = useTheme();
  const [barWidth, setBarWidth] = React.useState(0);
  const idx = Math.max(0, items.findIndex(it => it.key === value));
  const slide = useRef(new Animated.Value(idx)).current;
  useEffect(() => {
    Animated.spring(slide, {toValue: idx, useNativeDriver: true, speed: 22, bounciness: 4}).start();
  }, [idx, slide]);
  const n = Math.max(1, items.length);
  const itemW = barWidth > 0 ? (barWidth - 6) / n : 0;
  const indicatorX = slide.interpolate({
    inputRange: items.map((_, i) => i),
    outputRange: items.map((_, i) => i * itemW),
  });
  return (
    <View onLayout={e => setBarWidth(e.nativeEvent.layout.width)}
      style={[s.segment, {backgroundColor: t.panel, borderColor: t.glassBorder}]}>
      <Animated.View style={[s.segIndicator, {
        backgroundColor: t.accent, width: itemW,
        shadowColor: t.accent, shadowOpacity: 0.4, shadowRadius: 10, elevation: 6,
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

/** 选项卡片：选中时边框 + 图标 + 标题 + 徽章同步反馈（交互 4） */
export function OptionCard({title, desc, icon, selected, badge, onPress}: {
  title: string; desc?: string; icon?: string; selected: boolean; badge?: string; onPress: () => void;
}) {
  const {theme: t} = useTheme();
  const scale = useRef(new Animated.Value(1)).current;
  useEffect(() => {
    Animated.spring(scale, {toValue: selected ? 1.05 : 1, useNativeDriver: false, speed: 24, bounciness: 6}).start();
  }, [selected, scale]);
  return (
    <Press onPress={onPress} style={{borderRadius: 12, marginBottom: 10}}>
      <Animated.View style={[
        s.opt, {
          backgroundColor: selected ? (t.dark ? 'rgba(79,209,197,.09)' : 'rgba(14,156,143,.07)') : t.ghost,
          borderColor: selected ? t.accent : t.glassBorder,
          shadowColor: selected ? t.accent : 'transparent',
          shadowOpacity: selected ? 0.3 : 0, shadowRadius: 14, elevation: selected ? 8 : 0,
          transform: [{scale}],
        },
      ]}>
        <Text style={[s.optBadge, {
          color: selected ? t.onAccent : t.muted,
          backgroundColor: selected ? t.accent : t.ghost,
          borderColor: selected ? t.accent : t.line,
        }]}>{badge || (selected ? '已启用' : '未启用')}</Text>
        {icon ? (
          <View style={[s.optIcon, {backgroundColor: selected ? t.accent : t.overlay}]}>
            <Text style={[s.optIconText, {color: selected ? t.onAccent : t.muted}]}>{icon}</Text>
          </View>
        ) : null}
        <Text style={[s.optTitle, {color: selected ? t.accent : t.text}]}>{title}</Text>
        {desc ? <Text style={[s.optDesc, {color: t.muted}]}>{desc}</Text> : null}
      </Animated.View>
    </Press>
  );
}

/** 开关 */
export function Toggle({value, onChange, label}: {value: boolean; onChange: (v: boolean) => void; label?: string}) {
  const {theme: t} = useTheme();
  const x = useRef(new Animated.Value(value ? 20 : 0)).current;
  useEffect(() => { Animated.spring(x, {toValue: value ? 20 : 0, useNativeDriver: false, speed: 30, bounciness: 4}).start(); }, [value, x]);
  return (
    <TouchableOpacity onPress={() => onChange(!value)} style={s.toggleRow}>
      {label ? <Text style={[s.toggleLabel, {color: t.text}]}>{label}</Text> : null}
      <View style={[s.switch, {backgroundColor: value ? t.accent : t.line}]}>
        <Animated.View style={[s.knob, {transform: [{translateX: x}]}]} />
      </View>
    </TouchableOpacity>
  );
}

/** 购物车确认按钮：图标→对勾 + 角标弹跳 + 颜色跃迁（交互 6） */
export function CartButton({onAdd, label = '加入转存车'}: {onAdd: () => void; label?: string}) {
  const {theme: t} = useTheme();
  const [added, setAdded] = useState(false);
  const [count, setCount] = useState(0);
  const pop = useRef(new Animated.Value(1)).current;
  const bump = () => { pop.setValue(1.5); Animated.spring(pop, {toValue: 1, useNativeDriver: false, speed: 26, bounciness: 8}).start(); };
  return (
    <Press onPress={() => { const next = !added; setAdded(next); setCount(c => Math.max(0, c + (next ? 1 : -1))); bump(); onAdd(); }}
      style={{borderRadius: 11, minWidth: 168}}>
      <View style={[s.btn, {
        backgroundColor: added ? (t.dark ? 'rgba(95,208,155,.18)' : 'rgba(30,156,107,.12)') : t.ghost,
        borderColor: added ? t.ok : t.glassBorder,
      }]}>
        <Animated.View style={{transform: [{scale: pop}], position: 'absolute', right: 10, top: -8}}>
          {count > 0 ? <View style={[s.cartCount, {backgroundColor: t.gold}]}>
            <Text style={s.cartCountText}>{count}</Text>
          </View> : null}
        </Animated.View>
        <Text style={[s.btnText, {color: added ? t.ok : t.gold}]}>
          {added ? '✓ ' : '＋ '}{added ? '已加入转存车' : label}
        </Text>
      </View>
    </Press>
  );
}

/** 搜索图标平滑展开成输入框（交互 8），展开不丢浏览位置 */
export function SearchExpand({placeholder = '搜索资源 / 关键词', onSubmit}: {
  placeholder?: string; onSubmit?: (q: string) => void;
}) {
  const {theme: t} = useTheme();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const width = useRef(new Animated.Value(44)).current;
  const op = useRef(new Animated.Value(0)).current;
  const toggle = () => {
    const to = open ? 44 : 220;
    Animated.spring(width, {toValue: to, useNativeDriver: false, speed: 20, bounciness: 3}).start();
    Animated.timing(op, {toValue: open ? 0 : 1, duration: 240, useNativeDriver: false}).start();
    setOpen(!open);
  };
  return (
    <View style={[s.search, {borderColor: open ? t.accent : t.glassBorder, backgroundColor: t.panel}]}>
      <TouchableOpacity onPress={toggle} style={s.searchIcon}><Text style={{fontSize: 18, color: t.accent}}>⌕</Text></TouchableOpacity>
      <Animated.View style={{width, opacity: op}}>
        {open ? <TextInput autoFocus value={q} onChangeText={setQ} placeholder={placeholder}
          placeholderTextColor={t.muted} style={[s.searchInput, {color: t.text}]}
          onSubmitEditing={() => onSubmit && onSubmit(q)}
          onBlur={() => { if (!q) toggle(); }} /> : null}
      </Animated.View>
    </View>
  );
}

/** 悬浮收纳菜单：一个主按钮展开多项操作（交互 9） */
export function FabMenu({actions}: {actions: {label: string; icon: string; onPress: () => void}[]}) {
  const {theme: t} = useTheme();
  const [open, setOpen] = useState(false);
  const spread = useRef(new Animated.Value(0)).current;
  const rot = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    Animated.spring(spread, {toValue: open ? 1 : 0, useNativeDriver: false, speed: 22, bounciness: 5}).start();
    Animated.spring(rot, {toValue: open ? 1 : 0, useNativeDriver: false, speed: 22, bounciness: 5}).start();
  }, [open, spread, rot]);
  return (
    <View pointerEvents="box-none" style={s.fabWrap}>
      {actions.map((a, i) => {
        const y = spread.interpolate({inputRange: [0, 1], outputRange: [0, -58 * (i + 1)]});
        const sc = spread.interpolate({inputRange: [0, 1], outputRange: [0.6, 1]});
        const op = spread.interpolate({inputRange: [0, 1], outputRange: [0, 1]});
        return (
          <Animated.View key={i} pointerEvents={open ? 'auto' : 'none'}
            style={[s.fabItem, {opacity: op, transform: [{translateY: y}, {scale: sc}]}]}>
            <Text style={[s.fabLabel, {color: t.text, backgroundColor: t.panel, borderColor: t.glassBorder}]}>{a.label}</Text>
            <TouchableOpacity onPress={() => { setOpen(false); a.onPress(); }}
              style={[s.fabSub, {backgroundColor: t.panel, borderColor: t.glassBorder}]}>
              <Text style={{fontSize: 18, color: t.accent}}>{a.icon}</Text>
            </TouchableOpacity>
          </Animated.View>
        );
      })}
      <TouchableOpacity onPress={() => setOpen(v => !v)} activeOpacity={0.85}
        style={[s.fabMain, {backgroundColor: t.accent, borderColor: t.glassBorder,
          shadowColor: t.accent, shadowOpacity: 0.45, shadowRadius: 18, elevation: 12}]}>
        <Animated.Text style={[s.fabMainIcon, {color: t.onAccent, transform: [{rotate: rot.interpolate({inputRange: [0, 1], outputRange: ['0deg', '135deg']})}]}]}>＋</Animated.Text>
      </TouchableOpacity>
    </View>
  );
}

/** 加载 → 完成自然过渡（交互 10） */
export function LoadDone({duration = 1600, doneText = '扫描完成'}: {duration?: number; doneText?: string}) {
  const {theme: t} = useTheme();
  const [pct, setPct] = useState(0);
  const [done, setDone] = useState(false);
  useEffect(() => {
    const started = Date.now();
    const timer = setInterval(() => {
      const p = Math.min(100, ((Date.now() - started) / duration) * 100);
      setPct(p);
      if (p >= 100) { clearInterval(timer); setTimeout(() => setDone(true), 200); }
    }, 60);
    return () => clearInterval(timer);
  }, [duration]);
  return (
    <View style={[s.loader, {backgroundColor: t.ghost, borderColor: t.glassBorder}]}>
      {!done ? (
        <>
          {[0.72, 0.46, 0.88].map((w, i) => (
            <View key={i} style={[s.skLine, {width: `${Math.round(w * 100)}%`, backgroundColor: t.overlay}]} />
          ))}
          <View style={[s.progress, {backgroundColor: t.overlay}]}>
            <View style={[s.progressFill, {width: `${pct}%`, backgroundColor: t.accent}]} />
          </View>
        </>
      ) : (
        <View style={s.doneView}>
          <View style={[s.doneCheck, {backgroundColor: t.dark ? 'rgba(95,208,155,.14)' : 'rgba(30,156,107,.10)', borderColor: t.ok}]}>
            <Text style={{color: t.ok, fontSize: 22}}>✓</Text>
          </View>
          <Text style={[s.doneText, {color: t.text}]}>{doneText}</Text>
        </View>
      )}
    </View>
  );
}

const s = StyleSheet.create({
  segment: {flexDirection: 'row', borderWidth: 1, borderRadius: 10, padding: 3,
    marginHorizontal: 14, marginTop: 10, marginBottom: 8, position: 'relative', overflow: 'hidden'},
  segIndicator: {position: 'absolute', top: 3, bottom: 3, left: 3, borderRadius: 7, opacity: 0.95},
  segItem: {paddingVertical: 8, alignItems: 'center'},
  segText: {fontSize: 13, fontWeight: '700'},
  screen: {flex: 1},
  ambient: {position: 'absolute', top: -120, left: -80, right: -80, height: 320, opacity: 0.5,
    borderBottomLeftRadius: 200, borderBottomRightRadius: 200},
  header: {flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    paddingHorizontal: 16, paddingVertical: 14, borderBottomWidth: 1},
  headerText: {fontSize: 18, fontWeight: '700', letterSpacing: 1},
  scroll: {flex: 1},
  scrollContent: {padding: 14, paddingBottom: 72},
  panelHead: {marginBottom: 16, marginTop: 4},
  eyebrow: {fontSize: 10, fontWeight: '700', letterSpacing: 2.4, marginBottom: 6},
  panelTitle: {fontSize: 22, fontWeight: '700'},
  panelDesc: {fontSize: 13, marginTop: 6, lineHeight: 19},
  sectionTitle: {flexDirection: 'row', alignItems: 'center', marginTop: 22, marginBottom: 12},
  sectionLabel: {fontSize: 11, fontWeight: '700', letterSpacing: 1.4, marginRight: 10},
  sectionLine: {flex: 1, height: 1, opacity: 0.6},
  card: {borderWidth: 1, borderRadius: 14, padding: 16, marginBottom: 12, overflow: 'hidden'},
  cardHi: {position: 'absolute', top: 0, left: 0, right: 0, height: 1},
  statLabel: {fontSize: 14, fontWeight: '700'},
  statSub: {fontSize: 11, marginTop: 2},
  statNum: {fontSize: 28, fontWeight: '800', marginTop: 10, letterSpacing: 0.5},
  statUnit: {fontSize: 12, fontWeight: '500'},
  btn: {borderWidth: 1, borderRadius: 11, paddingVertical: 11, paddingHorizontal: 16,
    alignItems: 'center', justifyContent: 'center', minHeight: 44},
  btnText: {fontSize: 14, fontWeight: '700'},
  field: {marginBottom: 12},
  label: {fontSize: 10, fontWeight: '700', marginBottom: 6, letterSpacing: 1},
  input: {borderWidth: 1, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 10, fontSize: 14},
  row: {flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', paddingVertical: 6},
  rowLabel: {fontSize: 13, minWidth: 90},
  rowValue: {flex: 1, alignItems: 'flex-end'},
  notice: {fontSize: 13, lineHeight: 20, borderLeftWidth: 3, borderRadius: 8, padding: 10, marginVertical: 10},
  opt: {borderWidth: 1, borderRadius: 12, padding: 14},
  optBadge: {position: 'absolute', top: 12, right: 12, fontSize: 10, fontWeight: '700',
    paddingHorizontal: 8, paddingVertical: 3, borderRadius: 12, borderWidth: 1},
  optIcon: {width: 38, height: 38, borderRadius: 10, alignItems: 'center', justifyContent: 'center', marginBottom: 10},
  optIconText: {fontSize: 20},
  optTitle: {fontSize: 14, fontWeight: '700'},
  optDesc: {fontSize: 12, marginTop: 4, lineHeight: 17},
  toggleRow: {flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12, paddingVertical: 4},
  toggleLabel: {fontSize: 15, fontWeight: '600'},
  switch: {width: 46, height: 26, borderRadius: 13, padding: 3, justifyContent: 'center'},
  knob: {width: 20, height: 20, borderRadius: 10, backgroundColor: '#fff'},
  cartCount: {minWidth: 20, height: 20, borderRadius: 10, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 4},
  cartCountText: {color: '#08131A', fontSize: 11, fontWeight: '800', lineHeight: 20},
  search: {flexDirection: 'row', alignItems: 'center', borderWidth: 1, borderRadius: 11,
    height: 44, marginHorizontal: 14, marginTop: 10, overflow: 'hidden'},
  searchIcon: {width: 44, alignItems: 'center', justifyContent: 'center'},
  searchInput: {flex: 1, fontSize: 14, paddingRight: 12},
  fabWrap: {position: 'absolute', right: 18, bottom: 20, alignItems: 'flex-end', zIndex: 20},
  fabItem: {flexDirection: 'row', alignItems: 'center', marginBottom: 10},
  fabLabel: {fontSize: 12, fontWeight: '600', paddingHorizontal: 10, paddingVertical: 6,
    borderRadius: 8, borderWidth: 1, marginRight: 8},
  fabSub: {width: 42, height: 42, borderRadius: 21, borderWidth: 1, alignItems: 'center', justifyContent: 'center'},
  fabMain: {width: 54, height: 54, borderRadius: 27, borderWidth: 1, alignItems: 'center', justifyContent: 'center'},
  fabMainIcon: {fontSize: 28, fontWeight: '300', lineHeight: 30},
  loader: {borderWidth: 1, borderRadius: 12, padding: 16, marginBottom: 12},
  skLine: {height: 12, borderRadius: 6, marginBottom: 10},
  progress: {height: 4, borderRadius: 2, overflow: 'hidden', marginTop: 6},
  progressFill: {height: 4, borderRadius: 2},
  doneView: {alignItems: 'center', paddingVertical: 6},
  doneCheck: {width: 50, height: 50, borderRadius: 25, borderWidth: 1, alignItems: 'center', justifyContent: 'center', marginBottom: 10},
  doneText: {fontSize: 14, fontWeight: '700'},
});
