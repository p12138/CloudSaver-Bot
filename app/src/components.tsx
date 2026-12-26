import React, {useRef, useEffect, useState} from 'react';
import {
  View, Text, TextInput, TouchableOpacity, Pressable, Animated, Easing, StyleSheet, ActivityIndicator, ScrollView, PanResponder,
} from 'react-native';
import {useTheme} from './ThemeContext';
import {tick} from './haptics';
import {LiquidGlassFill} from './liquid';
import JellySwitch from './JellySwitch';
import {RexAtmosphere} from './rexui';
import {useSafeAreaInsets} from 'react-native-safe-area-context';
import {useNavigation} from '@react-navigation/native';
export {CompactSheet, HeatGrid} from './rexui';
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
export function Screen({children, title, right, topInset = true, embedded = false, scroll = true, bottomPad}: {
  children: React.ReactNode; title?: string; right?: React.ReactNode; topInset?: boolean; embedded?: boolean; scroll?: boolean; bottomPad?: number;
}) {
  const {theme: t} = useTheme();
  const insets = useSafeAreaInsets();
  const nav = useNavigation();
  const showBack = !embedded && nav.canGoBack();
  return (
    <RexAtmosphere style={s.screen}>
      {showBack || right ? (
        <View style={[s.topBarRow, {paddingTop: insets.top + 10, paddingHorizontal: 14}]}>
          {showBack ? (
            <Pressable onPress={() => nav.goBack()} hitSlop={{top: 10, bottom: 10, left: 10, right: 10}}
              style={[s.backCircle, {backgroundColor: t.panel, borderColor: t.glassBorder}]} accessibilityLabel="返回">
              <Text style={[s.backGlyph, {color: t.text}]}>‹</Text>
            </Pressable>
          ) : <View />}
          {right ? <View>{right}</View> : null}
        </View>
      ) : null}
      {scroll ? (
        <ScrollView style={s.scroll} contentContainerStyle={[
          s.scrollContent, !embedded && topInset ? {paddingTop: (showBack ? 8 : insets.top + 16)} : null,
          bottomPad !== undefined ? {paddingBottom: bottomPad} : null,
        ]} keyboardShouldPersistTaps="handled">{children}</ScrollView>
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





/* 按钮：纯白玻璃遮罩（高对比度）+ 水滴触感
 *  外观：纯白 1→.97 + 外侧中性暗轮廓 1px 托住白亮边 + 顶高光 + 单层柔影（无下部硬线）。
 *  字色：危险（删除/解绑等）红色；其余默认黑（深色主题浅字），点按后变橙 #D95F08。
 *  动效：按下 1→.91（95ms）+ 涟漪扩散（560ms）+ 最小停留 130ms → 松手 .91→1（680ms 柔和拖尾，无硬性回弹/无 1.10 过冲）+ 橙色余温 680ms 渐退。 */
export function Btn({title, onPress, kind = 'default', loading, disabled, compact = false, lite = false}: {
  title: string; onPress: () => void; kind?: 'default' | 'primary' | 'danger' | 'glass' | 'amber';
  loading?: boolean; disabled?: boolean; compact?: boolean; lite?: boolean;
}) {
  const {theme: t} = useTheme();
  const scale = useRef(new Animated.Value(1)).current;
  const rip = useRef(new Animated.Value(0)).current;
  const [hot, setHot] = useState(false);
  const pressToken = useRef(0);
  const hotTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const animRef = useRef<Animated.CompositeAnimation | null>(null);
  const downAt = useRef(0);

  useEffect(() => () => { if (hotTimer.current) clearTimeout(hotTimer.current); }, []);

  const pressIn = () => {
    pressToken.current += 1;
    downAt.current = Date.now();
    if (hotTimer.current) { clearTimeout(hotTimer.current); hotTimer.current = null; }
    animRef.current?.stop();
    setHot(false);
    animRef.current = Animated.timing(scale, {
      toValue: 0.91, duration: 95,
      easing: Easing.bezier(0.3, 0.8, 0.4, 1), useNativeDriver: true,
    });
    animRef.current.start();
    rip.setValue(0);
    Animated.timing(rip, {toValue: 1, duration: 560,
      easing: Easing.bezier(0.16, 0.7, 0.3, 1), useNativeDriver: true}).start();
  };
  const pressOut = () => {
    const tok = ++pressToken.current;
    const wait = Math.max(0, 130 - (Date.now() - downAt.current));
    const go = () => {
      if (tok !== pressToken.current) return;
      setHot(true);
      animRef.current?.stop();
      animRef.current = Animated.timing(scale, {
        toValue: 1, duration: 680,
        easing: Easing.bezier(0.22, 0.61, 0.36, 1), useNativeDriver: true,
      });
      animRef.current.start();
      if (hotTimer.current) clearTimeout(hotTimer.current);
      hotTimer.current = setTimeout(() => { if (tok === pressToken.current) setHot(false); }, 680);
    };
    if (wait > 0) setTimeout(go, wait); else go();
  };

  const danger = kind === 'danger';
  const baseInk = danger ? (t.dark ? '#FF9A93' : '#D4383C') : (t.dark ? '#F0F7FF' : '#111C29');
  const ink = danger ? baseInk : (hot ? '#D95F08' : baseInk);
  const r = compact ? 13 : 16;
  const light = !t.dark;

  // lite：列表行内极简按钮，保持单色底 + 细边、无柔影/涟漪层/暗轮廓层（方案 A 视图树减重不破坏）；
  // 但补回点按反馈：绑定 pressIn/pressOut → 原生驱动按下缩放 .91、松手 680ms 柔和回落、点按变橙 680ms，并加按下轻震动。
  if (lite) {
    const litePressIn = () => { tick(6); pressIn(); };
    return (
      <Pressable onPress={onPress} onPressIn={litePressIn} onPressOut={pressOut} disabled={disabled || loading}
        style={{opacity: disabled ? 0.48 : 1}}>
        <Animated.View style={[s.glassBtn, compact && s.glassBtnCompact, {
          borderRadius: r,
          backgroundColor: light ? 'rgba(255,255,255,.96)' : 'rgba(36,60,84,.90)',
          borderColor: light ? 'rgba(15,32,56,.12)' : 'rgba(255,214,176,.42)',
          elevation: 0,
          transform: [{scale}],
        }]}>
          {loading ? <ActivityIndicator color={ink} size="small" /> :
            <Text style={[s.tapLabel, {color: ink}, compact && {fontSize: 12}]}>{title}</Text>}
        </Animated.View>
      </Pressable>
    );
  }

  return (
    <Pressable onPress={onPress} onPressIn={pressIn} onPressOut={pressOut}
      disabled={disabled || loading}
      style={{opacity: disabled ? 0.48 : 1}}>
      <Animated.View style={[s.glassBtn, compact && s.glassBtnCompact, {
        borderRadius: r,
        backgroundColor: light ? 'rgba(255,255,255,.97)' : 'rgba(52,78,106,.96)',
        borderColor: light ? '#FFFFFF' : 'rgba(255,214,176,.46)',
        elevation: 0,
        transform: [{scale}],
        shadowColor: light ? '#101A2A' : '#000000',
        shadowOpacity: light ? 0.34 : 0.58,
        shadowRadius: 8.5,
        shadowOffset: {width: 0, height: 4},
      }]}>
        {/* 外侧中性暗轮廓 1px 托住白亮边（RN 无 outline，绝对定位外扩 1px 描边层） */}
        <View pointerEvents="none" style={[s.btnRim, {
          borderRadius: r + 1,
          borderColor: light ? 'rgba(28,34,44,.16)' : 'rgba(0,0,0,.48)',
        }]} />
        {/* 水滴涟漪：从中心扩散的半透明水波环，原生驱动零重渲染 */}
        <Animated.View pointerEvents="none" style={[s.btnRip, {
          opacity: rip.interpolate({inputRange: [0, 0.55, 1], outputRange: [0.55, 0.3, 0]}),
          transform: [{scale: rip.interpolate({inputRange: [0, 1], outputRange: [0.12, 1]})}],
          borderColor: 'rgba(255,255,255,.6)',
        }]} />
        {loading ? <ActivityIndicator color={ink} size="small" /> :
          <Text style={[s.tapLabel, {color: ink}, compact && {fontSize: 12}]}>{title}</Text>}
      </Animated.View>
    </Pressable>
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





/** 选项卡片：选中时边框 + 背景 + 图标 + 标题 + 徽章整卡同步反馈（交互 4） */
export function Toggle({value, onChange, label}: {value: boolean; onChange: (v: boolean) => void; label?: string}) {
  return <JellySwitch value={value} onChange={onChange} label={label} />;
}

/** 购物车确认按钮：图标→对勾 + 角标弹跳 + 颜色跃迁（交互 6）。
 *  双模式：传 added 则受控（用于结果行逐条转存），不传则内部自管理。 */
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
const s = StyleSheet.create({
  topBarRow: {flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingBottom: 6},
  backCircle: {width: 40, height: 40, borderRadius: 20, borderWidth: 1, alignItems: 'center', justifyContent: 'center'},
  backGlyph: {fontSize: 28, lineHeight: 40, marginTop: 2, paddingLeft: 3, textAlign: 'center', transform: [{translateX: -8}, {translateY: -5}]},
  // v16 玻璃镜片按钮（dock 镜片同款配方）
  glassBtn: {borderRadius: 16, paddingVertical: 13, paddingHorizontal: 22, alignItems: 'center', justifyContent: 'center',
    minHeight: 50, borderWidth: 1, elevation: 0, overflow: 'visible'},
  glassBtnShadowFar: {...StyleSheet.absoluteFillObject},
  glassBtnShadowNear: {...StyleSheet.absoluteFillObject},
  glassBtnCompact: {minHeight: 40, paddingVertical: 8, paddingHorizontal: 14, borderRadius: 13},
  glassBtnFill: {position: 'absolute', left: 0, right: 0, top: 0, bottom: 0, overflow: 'hidden'},
  btnRim: {...StyleSheet.absoluteFillObject, margin: -1, borderWidth: 1},
  btnRip: {position: 'absolute', width: 180, height: 180, borderRadius: 90, marginLeft: -90, marginTop: -90,
    left: '50%', top: '50%', borderWidth: 1, backgroundColor: 'rgba(255,255,255,.22)'},
  tapLabel: {fontSize: 14, fontWeight: '700'},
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
  fabMainIcon: {fontSize: 28, fontWeight: '300', lineHeight: 30, textAlign: 'center'},
  loader: {borderWidth: 1, borderRadius: 12, padding: 16, marginBottom: 12},
  skLine: {height: 12, borderRadius: 6, marginBottom: 10},
  progress: {height: 4, borderRadius: 2, overflow: 'hidden', marginTop: 6},
  progressFill: {height: 4, borderRadius: 2},
  doneView: {alignItems: 'center', paddingVertical: 6},
  doneCheck: {width: 50, height: 50, borderRadius: 25, borderWidth: 1, alignItems: 'center', justifyContent: 'center', marginBottom: 10},
  doneText: {fontSize: 14, fontWeight: '700'},
});
