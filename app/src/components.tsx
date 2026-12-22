import React, {useRef, useEffect, useState} from 'react';
import {
  View, Text, TextInput, TouchableOpacity, Animated, StyleSheet, ActivityIndicator, ScrollView, PanResponder,
} from 'react-native';
import {useTheme} from './ThemeContext';
import {tick} from './haptics';
import {LiquidGlassFill} from './liquid';
import {CloudLoader, RexAtmosphere} from './rexui';
export {Plate, SourceBadge, Toast, CloudLoader, CompactSheet, FeatureCard, HeatGrid, DashboardHero, MetricTile, FilterChip, ProgressRail, EmptyState, Skeleton} from './rexui';
export {ToastBridge, useToast, ToastProvider} from './toast';

/** 按压回弹 + 光晕阴影同步收缩 + 触点光斑跟随 + 玻璃反光浮起（交互 1/2/3）。
 *  注意：transform 只能用数值，百分比字符串会在原生层抛错导致闪退。
 *  阴影用彩色光晕 View 模拟，不用 elevation（规避 Android 白块）。 */
export function Press({children, onPress, disabled, style, activeOpacity = 1}: {
  children: React.ReactNode; onPress: () => void; disabled?: boolean;
  style?: any; activeOpacity?: number;
}) {
  const {theme: t} = useTheme();
  const v = useRef(new Animated.Value(0)).current;
  const hx = useRef(new Animated.Value(0)).current;   // 光斑圆心 X
  const hy = useRef(new Animated.Value(0)).current;   // 触点 Y 定位光斑
  const hs = useRef(new Animated.Value(0.2)).current; // 光斑扩散 scale（数值，非百分比）
  const ho = useRef(new Animated.Value(0)).current;   // 光斑透明度
  const float = useRef(new Animated.Value(0)).current; // 常态轻微浮起
  const R = 72; // 光斑直径 144
  const animate = (to: number) => Animated.spring(v, {
    toValue: to, useNativeDriver: false, speed: 28, bounciness: 7,
  }).start();
  useEffect(() => {
    const a = Animated.loop(Animated.sequence([
      Animated.timing(float, {toValue: 1, duration: 2200, useNativeDriver: false}),
      Animated.timing(float, {toValue: 0, duration: 2200, useNativeDriver: false}),
    ]));
    a.start();
    return () => a.stop();
  }, [float]);
  const onIn = (e: any) => {
    if (!disabled) tick(8); // 按下即反馈（不是松手才震），手感跟手
    const loc = e && e.nativeEvent;
    hx.setValue((loc ? loc.locationX : 0) - R);
    hy.setValue((loc ? loc.locationY : 0) - R);
    hs.setValue(0.25);
    ho.setValue(t.dark ? 0.34 : 0.26);
    Animated.timing(hs, {toValue: 1.25, duration: 440, useNativeDriver: false}).start();
    Animated.timing(ho, {toValue: t.dark ? 0.10 : 0.07, duration: 440, useNativeDriver: false}).start();
    animate(1);
  };
  const onOut = () => {
    Animated.timing(ho, {toValue: 0, duration: 180, useNativeDriver: false}).start();
    animate(0);
  };
  const scale = v.interpolate({inputRange: [0, 1], outputRange: [1, 0.94]});
  const lift = float.interpolate({inputRange: [0, 1], outputRange: [0, -2]});
  // 按下时压缩浮起位移与光晕，松手回弹；常态保持轻微浮起呼吸
  const y = Animated.add(lift, v.interpolate({inputRange: [0, 1], outputRange: [0, 2]}));
  const glowScale = v.interpolate({inputRange: [0, 1], outputRange: [1, 0.9]});
  const glowOpacity = v.interpolate({inputRange: [0, 1], outputRange: [0.55, 0.2]});
  return (
    <Animated.View style={[
      {
        transform: [{scale}, {translateY: y}],
        backgroundColor: 'transparent',
        borderRadius: 12,
      },
      style,
    ]}>
      {/* 彩色光晕阴影：浮起时更明显，按下时收缩变淡（非 elevation，Android 安全） */}
      <Animated.View pointerEvents="none" style={{
        position: 'absolute', left: 0, right: 0, top: 4, bottom: -4,
        borderRadius: 16, backgroundColor: t.glow,
        opacity: glowOpacity, transform: [{scale: glowScale}],
      }} />
      <TouchableOpacity
        disabled={disabled} activeOpacity={activeOpacity}
        onPress={onPress}
        onPressIn={onIn} onPressOut={onOut}
        style={{borderRadius: 12, overflow: 'hidden'}}>
        <Animated.View pointerEvents="none" style={{
          position: 'absolute', left: 0, top: 0, width: R * 2, height: R * 2,
          borderRadius: R, backgroundColor: t.accent, opacity: ho,
          transform: [{translateX: hx}, {translateY: hy}, {scale: hs}],
        }} />
        {children}
      </TouchableOpacity>
    </Animated.View>
  );
}

/** 底部三大类导航图标：统一线性几何绘制（无 emoji，无 svg 依赖）。
 *  kind: netdisk=云盘 / setting=设置 / local=本机服务 */
export function TabIcon({kind, color, size = 22}: {kind: 'netdisk' | 'setting' | 'local'; color: string; size?: number}) {
  const b = size * 0.09; // 线宽
  if (kind === 'netdisk') {
    // 云盘：云朵弧线 + 顶部托盘
    return (
      <View style={{width: size, height: size}}>
        <View style={{position: 'absolute', left: size * 0.12, top: size * 0.46,
          width: size * 0.76, height: size * 0.3, borderRadius: size * 0.15,
          borderWidth: b, borderColor: color}} />
        <View style={{position: 'absolute', left: size * 0.2, top: size * 0.2,
          width: size * 0.44, height: size * 0.44, borderRadius: size * 0.22,
          borderWidth: b, borderColor: color, borderBottomWidth: 0}} />
      </View>
    );
  }
  if (kind === 'setting') {
    // 设置：齿轮环形 + 中心圆点 + 四向齿
    return (
      <View style={{width: size, height: size, alignItems: 'center', justifyContent: 'center'}}>
        <View style={{width: size * 0.56, height: size * 0.56, borderRadius: size * 0.28,
          borderWidth: b, borderColor: color, alignItems: 'center', justifyContent: 'center'}}>
          <View style={{width: size * 0.18, height: size * 0.18, borderRadius: size * 0.09, backgroundColor: color}} />
        </View>
        {[0, 90, 180, 270].map(deg => (
          <View key={deg} style={{position: 'absolute', width: b * 1.4, height: size * 0.2, backgroundColor: color,
            transform: [{rotate: `${deg}deg`}]}} />
        ))}
      </View>
    );
  }
  // local：服务器机柜（三层横线 + 侧边指示灯）
  return (
    <View style={{width: size, height: size, justifyContent: 'center'}}>
      {[0, 1].map(i => (
        <View key={i} style={{height: size * 0.34, borderRadius: size * 0.1, borderWidth: b, borderColor: color,
          marginTop: i ? size * 0.08 : 0, flexDirection: 'row', alignItems: 'center', paddingHorizontal: size * 0.12}}>
          <View style={{width: size * 0.1, height: size * 0.1, borderRadius: size * 0.05, backgroundColor: color}} />
          <View style={{width: size * 0.28, height: b, backgroundColor: color, marginLeft: size * 0.1}} />
        </View>
      ))}
    </View>
  );
}

/** 页面容器：深海渐变底（两层模拟）+ 顶部环境光 */
export function Screen({children, title, right, topInset = true, embedded = false, scroll = true}: {
  children: React.ReactNode; title?: string; right?: React.ReactNode; topInset?: boolean; embedded?: boolean; scroll?: boolean;
}) {
  const {theme: t} = useTheme();
  return (
    <RexAtmosphere style={s.screen}>
      {title && !embedded ? (
        <View style={[s.header, {borderBottomColor: t.line, backgroundColor: t.bg2}]}>
          <Text style={[s.headerText, {color: t.text}]}>{title}</Text>
          {right}
        </View>
      ) : null}
      {scroll ? (
        <ScrollView style={s.scroll} contentContainerStyle={[
          s.scrollContent, !embedded && topInset ? {paddingTop: 72} : null,
        ]}>{children}</ScrollView>
      ) : (
        <View style={s.scroll}>{children}</View>
      )}
    </RexAtmosphere>
  );
}

/** 面板头：eyebrow + 标题 + 描述 */
export function PanelHead({eyebrow, title, desc}: {eyebrow?: string; title: string; desc?: string}) {
  const {theme: t} = useTheme();
  return (
    <View style={s.panelHead}>
      {eyebrow ? <View style={[s.heroChip, {borderColor: t.accent, backgroundColor: t.ghost}]}>
        <View style={[s.heroChipDot, {backgroundColor: t.accent}]} />
        <Text style={[s.heroChipText, {color: t.accent}]}>{eyebrow.toUpperCase()}</Text>
      </View> : null}
      <Text style={[s.panelTitle, {color: t.text}]}>{title}</Text>
      {desc ? <Text style={[s.panelDesc, {color: t.textDim}]}>{desc}</Text> : null}
      <View style={[s.heroUnderline, {backgroundColor: t.accent}]} />
    </View>
  );
}

/** 分区标题：右侧带渐隐分隔线 */
export function SectionTitle({children}: {children: React.ReactNode}) {
  const {theme: t} = useTheme();
  return (
    <View style={s.sectionTitle}>
      <View style={{width: 3, height: 12, borderRadius: 2, backgroundColor: t.accent, marginRight: 8}} />
      <Text style={[s.sectionLabel, {color: t.muted}]}>{children}</Text>
      <View style={[s.sectionLine, {backgroundColor: t.line}]} />
    </View>
  );
}

/** 玻璃卡片：半透明面板 + 亮边框 + 内高光 + 极光反光 + 发光阴影（交互 3） */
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
        shadowColor: glow ? t.accent : t.glow,
        shadowOpacity: glow ? 0.22 : 0.08,
        shadowRadius: glow ? 20 : 12,
        elevation: 0,
      },
    ]}>
      <LiquidGlassFill radius={14} />
      {/* 透明反光：左上镜面高光带，随卡片浮起常驻 */}
      <View pointerEvents="none" style={[s.cardHi, {backgroundColor: t.hi}]} />
      <View pointerEvents="none" style={[s.cardRail, {backgroundColor: glow ? t.accent : t.glassBorder}]} />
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
  const amber = kind === 'amber';
  // default / glass 统一为「透明底 + 青色描边 + 青字」，彻底去掉浅灰白底（白条根源）
  const bg = primary ? t.accent : danger ? t.danger
    : amber ? (t.dark ? 'rgba(200,200,200,.16)' : 'rgba(0,0,0,.12)')
    : 'transparent';
  const color = primary || danger ? t.onAccent : amber ? t.gold : t.accent;
  const border = primary ? t.accent : danger ? t.danger : amber ? t.gold : t.accent;
  return (
    <Press onPress={onPress} disabled={disabled || loading}
      style={{opacity: disabled ? 0.5 : 1, borderRadius: 11}}>
      <View style={[s.btn, {backgroundColor: bg, borderColor: border,
        shadowColor: primary ? t.accent : 'transparent',
        shadowOpacity: primary ? 0.3 : 0, shadowRadius: 12, elevation: primary ? 8 : 0}]}>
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

/** 低调内联提示：小圆点 + 小字，无白底色条，不再像一块大白条 */
export function Notice({text, tone = 'info'}: {text: string; tone?: 'info' | 'err' | 'ok'}) {
  const {theme: t} = useTheme();
  const color = tone === 'err' ? t.danger : tone === 'ok' ? t.ok : t.muted;
  return (
    <View style={s.notice}>
      <View style={[s.noticeDot, {backgroundColor: color}]} />
      <Text style={[s.noticeText, {color}]}>{text}</Text>
    </View>
  );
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
  const onChangeRef = React.useRef(onChange);
  onChangeRef.current = onChange;
  const pan = React.useMemo(() => PanResponder.create({
    onStartShouldSetPanResponder: () => false,
    onMoveShouldSetPanResponder: (_e: any, g: any) => Math.abs(g.dx) > 24 && Math.abs(g.dx) > Math.abs(g.dy) * 1.4,
    onPanResponderRelease: (_e: any, g: any) => {
      const cur = Math.max(0, items.findIndex(it => it.key === value));
      if (g.dx < -28 && cur < items.length - 1) { tick(8); onChangeRef.current(items[cur + 1].key); }
      else if (g.dx > 28 && cur > 0) { tick(8); onChangeRef.current(items[cur - 1].key); }
    },
  }), [items, value]);
  const n = Math.max(1, items.length);
  const itemW = barWidth > 0 ? (barWidth - 6) / n : 0;
  const indicatorX = slide.interpolate({
    inputRange: items.map((_, i) => i),
    outputRange: items.map((_, i) => i * itemW),
  });
  return (
    <View {...pan.panHandlers} onLayout={e => setBarWidth(e.nativeEvent.layout.width)}
      style={[s.segment, {backgroundColor: 'transparent', borderColor: t.accent}]}>
      <Animated.View style={[s.segIndicator, {
        backgroundColor: t.accent, width: itemW,
        shadowColor: t.accent, shadowOpacity: 0.32, shadowRadius: 12, elevation: 0,
        transform: [{translateX: indicatorX}],
      }]} />
      {items.map(it => {
        const active = it.key === value;
        return (
          <Press key={it.key} onPress={() => onChange(it.key)} style={{flex: 1, borderRadius: 8}}>
            <View style={[s.segItem, {
              borderWidth: active ? 0 : 1,
              borderColor: t.accent,
              borderRadius: 8,
            }]}>
              <Text style={[s.segText, {color: active ? t.onAccent : t.accent}]}>{it.label}</Text>
            </View>
          </Press>
        );
      })}
    </View>
  );
}

/** 选项卡片：选中时边框 + 背景 + 图标 + 标题 + 徽章整卡同步反馈（交互 4） */
export function OptionCard({title, desc, icon, selected, badge, onPress, flex}: {
  title: string; desc?: string; icon?: string; selected: boolean; badge?: string; onPress: () => void; flex?: boolean;
}) {
  const {theme: t} = useTheme();
  const scale = useRef(new Animated.Value(1)).current;
  useEffect(() => {
    Animated.spring(scale, {toValue: selected ? 1.04 : 1, useNativeDriver: false, speed: 24, bounciness: 6}).start();
  }, [selected, scale]);
  const badgeText = badge || (selected ? '已启用' : '未启用');
  return (
    <Press onPress={onPress} style={{borderRadius: 14, marginBottom: 12, flex: flex ? 1 : undefined}}>
      <Animated.View style={[
        s.opt, {
          backgroundColor: selected ? t.overlay : t.ghost,
          borderColor: selected ? t.accent : t.glassBorder,
          shadowColor: selected ? t.accent : 'transparent',
          shadowOpacity: selected ? 0.20 : 0, shadowRadius: 16, elevation: selected ? 6 : 0,
          transform: [{scale}],
        },
      ]}>
        <LiquidGlassFill radius={14} />
        <Text style={[s.optBadge, {
          color: selected ? t.onAccent : t.muted,
          backgroundColor: selected ? t.accent : t.ghost,
          borderColor: selected ? t.accent : t.line,
        }]}>{badgeText}</Text>
        {icon ? (
          <View style={[s.optIcon, {backgroundColor: selected ? t.accent : t.overlay}]}>
            <Text style={[s.optIconText, {color: selected ? t.onAccent : t.muted}]}>{icon}</Text>
          </View>
        ) : null}
        <Text style={[s.optTitle, {color: selected ? t.accent : t.text}]}>{title}</Text>
        <Text style={[s.optDesc, {color: selected ? t.textDim : t.muted}]}>
          {selected ? `已启用 · ${desc || '当前生效'}` : (desc || '点按启用')}
        </Text>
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
    <TouchableOpacity onPressIn={() => tick(8)} onPress={() => onChange(!value)} style={s.toggleRow}>
      {label ? <Text style={[s.toggleLabel, {color: t.text}]}>{label}</Text> : null}
      <View style={[s.switch, {backgroundColor: value ? t.accent : t.line}]}>
        <Animated.View style={[s.knob, {transform: [{translateX: x}]}]} />
      </View>
    </TouchableOpacity>
  );
}

/** 购物车确认按钮：图标→对勾 + 角标弹跳 + 颜色跃迁（交互 6）。
 *  双模式：传 added 则受控（用于结果行逐条转存），不传则内部自管理。 */
export function CartButton({onAdd, label = '加入转存车', added: addedProp, busy, compact}: {
  onAdd: () => void; label?: string;
  added?: boolean; busy?: boolean; compact?: boolean;
}) {
  const {theme: t} = useTheme();
  const [selfAdded, setSelfAdded] = useState(false);
  const [count, setCount] = useState(0);
  const pop = useRef(new Animated.Value(1)).current;
  const added = addedProp !== undefined ? addedProp : selfAdded;
  const bump = () => { pop.setValue(1.5); Animated.spring(pop, {toValue: 1, useNativeDriver: false, speed: 26, bounciness: 8}).start(); };
  const tap = () => {
    if (busy) return;
    if (addedProp === undefined) {
      const next = !selfAdded;
      setSelfAdded(next);
      setCount(c => Math.max(0, c + (next ? 1 : -1)));
    }
    bump();
    onAdd();
  };
  const text = busy ? '转存中…' : (added ? (compact ? '已存' : '✓ 已加入转存车') : (compact ? '转存' : label));
  return (
    <Press onPress={tap} style={{borderRadius: 11, minWidth: compact ? 62 : 168}}>
      <View style={[s.btn, {
        backgroundColor: added ? (t.dark ? 'rgba(95,208,155,.18)' : 'rgba(30,156,107,.12)') : t.ghost,
        borderColor: added ? t.ok : t.glassBorder,
        paddingVertical: compact ? 7 : 11, paddingHorizontal: compact ? 10 : 16, minHeight: compact ? 34 : 44,
      }]}>
        {!compact ? (
          <Animated.View style={{transform: [{scale: pop}], position: 'absolute', right: 10, top: -8}}>
            {count > 0 ? <View style={[s.cartCount, {backgroundColor: t.gold}]}>
              <Text style={s.cartCountText}>{count}</Text>
            </View> : null}
          </Animated.View>
        ) : null}
        <Text style={[s.btnText, {color: added ? t.ok : t.gold, fontSize: compact ? 12 : 14}]}>
          {busy ? '' : (added ? '✓ ' : '＋ ')}{text}
        </Text>
      </View>
    </Press>
  );
}

/** 搜索图标平滑展开成输入框（交互 8），展开不丢浏览位置。
 *  展开后图标兼作提交按钮，busy 时显示转圈。 */
export function SearchExpand({placeholder = '搜索资源 / 关键词', onSubmit, busy}: {
  placeholder?: string; onSubmit?: (q: string) => void; busy?: boolean;
}) {
  const {theme: t} = useTheme();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const width = useRef(new Animated.Value(44)).current;
  const op = useRef(new Animated.Value(0)).current;
  const submit = () => { if (q.trim() && onSubmit) onSubmit(q.trim()); };
  const collapse = () => {
    Animated.spring(width, {toValue: 44, useNativeDriver: false, speed: 20, bounciness: 3}).start();
    Animated.timing(op, {toValue: 0, duration: 200, useNativeDriver: false}).start();
    setOpen(false);
  };
  const onIcon = () => {
    if (!open) {
      Animated.spring(width, {toValue: 240, useNativeDriver: false, speed: 20, bounciness: 3}).start();
      Animated.timing(op, {toValue: 1, duration: 240, useNativeDriver: false}).start();
      setOpen(true);
    } else submit();
  };
  return (
    <View style={[s.search, {borderColor: open ? t.accent : t.glassBorder, backgroundColor: t.panel}]}>
      <TouchableOpacity onPressIn={() => tick(8)} onPress={onIcon} style={s.searchIcon}>
        <Text style={{fontSize: 18, color: t.accent}}>{busy ? '◌' : '⌕'}</Text>
      </TouchableOpacity>
      <Animated.View style={{width, opacity: op}}>
        {open ? <TextInput autoFocus value={q} onChangeText={setQ} placeholder={placeholder}
          placeholderTextColor={t.muted} style={[s.searchInput, {color: t.text}]}
          onSubmitEditing={submit}
          onBlur={() => { if (!q) collapse(); }} /> : null}
      </Animated.View>
    </View>
  );
}

/** 悬浮收纳菜单：一个主按钮展开多项操作（交互 9）。
 *  斜向扇面展开——各操作绝对定位到同一点后按 idx 错开，绝重叠；展开加遮罩点空白收起。 */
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
    <View pointerEvents="box-none" style={StyleSheet.absoluteFillObject}>
      {open ? (
        <TouchableOpacity activeOpacity={1} onPress={() => setOpen(false)}
          style={[StyleSheet.absoluteFillObject, {
            backgroundColor: t.dark ? 'rgba(0,0,0,.45)' : 'rgba(10,20,30,.28)', zIndex: 18,
          }]} />
      ) : null}
      <View pointerEvents="box-none" style={[s.fabWrap, {zIndex: 20}]}>
        {actions.map((a, i) => {
          // 横向左侧一行展开：只在 X 轴错开，Y 轴归零，与主按钮排成一行
          const dx = spread.interpolate({inputRange: [0, 1], outputRange: [0, -(i + 1) * 68]});
          const dy = spread.interpolate({inputRange: [0, 1], outputRange: [0, -(i + 1) * 0]});
          const sc = spread.interpolate({inputRange: [0, 1], outputRange: [0.5, 1]});
          const op = spread.interpolate({inputRange: [0, 1], outputRange: [0, 1]});
          return (
            <Animated.View key={i} pointerEvents={open ? 'auto' : 'none'}
              style={[s.fabItem, {opacity: op, transform: [{translateX: dx}, {translateY: dy}, {scale: sc}]}]}>
              <TouchableOpacity onPressIn={() => tick(10)} onPress={() => { setOpen(false); a.onPress(); }}
                style={[s.fabSub, {backgroundColor: t.panel, borderColor: t.accent,
                  shadowColor: t.accent, shadowOpacity: 0.35, shadowRadius: 12, elevation: 8}]}>
                <Text style={{fontSize: 18, color: t.accent}}>{a.icon}</Text>
              </TouchableOpacity>
              <Text numberOfLines={1} style={[s.fabLabel, {color: t.text, backgroundColor: 'transparent', borderWidth: 0}]}>{a.label}</Text>
            </Animated.View>
          );
        })}
        <TouchableOpacity onPressIn={() => tick(8)} onPress={() => setOpen(v => !v)} activeOpacity={0.85}
          style={[s.fabMain, {backgroundColor: t.accent, borderColor: t.glassBorder,
            shadowColor: t.accent, shadowOpacity: 0.45, shadowRadius: 18, elevation: 12}]}>
          <Animated.Text style={[s.fabMainIcon, {color: t.onAccent, transform: [{rotate: rot.interpolate({inputRange: [0, 1], outputRange: ['0deg', '135deg']})}]}]}>＋</Animated.Text>
        </TouchableOpacity>
      </View>
    </View>
  );
}

/** 加载 → 完成自然过渡（交互 10）。
 *  running=true 开始，转 false 后保证至少展示 minShow、完成态停留 doneHold 才隐藏，
 *  避免搜索太快时一闪而过。 */
export function LoadDone({duration = 1600, doneText = '扫描完成', running = true,
  minShow = 900, doneHold = 700}: {
  duration?: number; doneText?: string; running?: boolean; minShow?: number; doneHold?: number;
}) {
  const {theme: t} = useTheme();
  const [pct, setPct] = useState(0);
  const [done, setDone] = useState(false);
  const [visible, setVisible] = useState(false);
  const started = useRef(Date.now());
  const prevRunning = useRef(running);
  // running 上升沿：重置并开始一轮展示
  useEffect(() => {
    if (running && !prevRunning.current) {
      started.current = Date.now();
      setPct(0); setDone(false); setVisible(true);
    }
    prevRunning.current = running;
  }, [running]);
  // 进度推进（完成后停止定时器）
  useEffect(() => {
    if (done || !visible) return;
    const timer = setInterval(() => {
      setPct(Math.min(100, ((Date.now() - started.current) / duration) * 100));
    }, 60);
    return () => clearInterval(timer);
  }, [duration, done, visible]);
  // running 下降沿：补足最小展示时长 → 切完成态 → 停留后隐藏
  useEffect(() => {
    if (running || !visible) return;
    const wait = Math.max(0, minShow - (Date.now() - started.current));
    let t2: any;
    const t1 = setTimeout(() => {
      setPct(100); setDone(true);
      t2 = setTimeout(() => setVisible(false), doneHold);
    }, wait);
    return () => { clearTimeout(t1); if (t2) clearTimeout(t2); };
  }, [running, visible, minShow, doneHold]);
  if (!visible) return null;
  return (
    <View style={[s.loader, {backgroundColor: t.ghost, borderColor: t.glassBorder}]}>
      {!done ? (
        <>
          <CloudLoader label="处理中" />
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
  segment: {flexDirection: 'row', borderWidth: 1, borderRadius: 14, padding: 4,
    marginHorizontal: 14, marginTop: 10, marginBottom: 8, position: 'relative', overflow: 'hidden'},
  segIndicator: {position: 'absolute', top: 4, bottom: 4, left: 4, borderRadius: 10, opacity: 1},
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
  panelHead: {marginBottom: 18, marginTop: 4, position: 'relative', minHeight: 104},
  eyebrow: {fontSize: 10, fontWeight: '800', letterSpacing: 2.4, marginBottom: 6},
  panelTitle: {fontSize: 34, fontWeight: '900', letterSpacing: 0.5, marginTop: 6},
  panelDesc: {fontSize: 13, marginTop: 8, lineHeight: 20, maxWidth: '92%'},
  heroOrb: {position: 'absolute', top: -46, right: -30, width: 150, height: 150, borderRadius: 75, opacity: 0.9},
  heroChip: {flexDirection: 'row', alignItems: 'center', alignSelf: 'flex-start', borderWidth: 1, borderRadius: 20, paddingHorizontal: 10, paddingVertical: 4},
  heroChipDot: {width: 6, height: 6, borderRadius: 3, marginRight: 7},
  heroChipText: {fontSize: 10, fontWeight: '800', letterSpacing: 2},
  heroUnderline: {width: 40, height: 3, borderRadius: 2, marginTop: 14, opacity: 0.9},
  sectionTitle: {flexDirection: 'row', alignItems: 'center', marginTop: 26, marginBottom: 16},
  sectionLabel: {fontSize: 11, fontWeight: '700', letterSpacing: 1.4, marginRight: 10},
  sectionLine: {flex: 1, height: 1, opacity: 0.6},
  card: {borderWidth: 1, borderRadius: 18, padding: 18, marginBottom: 16, overflow: 'hidden'},
  cardHi: {position: 'absolute', top: 0, left: 0, right: 0, height: 1},
  cardRail: {position: 'absolute', left: 0, top: 12, bottom: 12, width: 4, borderRadius: 2, opacity: 0.95},
  statLabel: {fontSize: 14, fontWeight: '700'},
  statSub: {fontSize: 11, marginTop: 2},
  statNum: {fontSize: 28, fontWeight: '800', marginTop: 10, letterSpacing: 0.5},
  statUnit: {fontSize: 12, fontWeight: '500'},
  btn: {borderWidth: 1, borderRadius: 13, paddingVertical: 14, paddingHorizontal: 22,
    alignItems: 'center', justifyContent: 'center', minHeight: 50},
  btnText: {fontSize: 14, fontWeight: '700'},
  field: {marginBottom: 16},
  label: {fontSize: 10, fontWeight: '700', marginBottom: 6, letterSpacing: 1},
  input: {borderWidth: 1, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 10, fontSize: 14},
  row: {flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', paddingVertical: 6},
  rowLabel: {fontSize: 13, minWidth: 90},
  rowValue: {flex: 1, alignItems: 'flex-end'},
  notice: {flexDirection: 'row', alignItems: 'flex-start', marginVertical: 8, paddingHorizontal: 2},
  noticeDot: {width: 5, height: 5, borderRadius: 3, marginTop: 6, marginRight: 8},
  noticeText: {flex: 1, fontSize: 12, lineHeight: 18},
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
  fabWrap: {position: 'absolute', right: 18, bottom: 20, alignItems: 'flex-end'},
  fabItem: {position: 'absolute', right: 0, bottom: 4, width: 64, alignItems: 'center'},
  fabLabel: {position: 'absolute', top: 50, left: 0, width: 64, fontSize: 11, fontWeight: '600', textAlign: 'center'},
  fabSub: {width: 46, height: 46, borderRadius: 23, borderWidth: 1, alignItems: 'center', justifyContent: 'center'},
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
