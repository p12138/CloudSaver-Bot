// GlassSelectMenu.tsx —— 右下角胶囊 ↔ 选择菜单（同一块玻璃）
// 对齐 design-demos/v3/glass-select-menu.html：
//   · 胶囊 158×44（圆角 22）按下后向左上撑开为 300×364 面板（圆角 32），右下角锚点不动
//   · 撑开用 Easing.out(Easing.back) 轻微过冲后停稳（约 560ms）
//   · 背景暗幕 + 全屏模糊随进度渐显；玻璃保持半透明 + 顶部/右缘细亮线 + 内倒角亮边
//   · 五个选项自下而上依次浮现（底部先，间隔 50ms）
//   · 按住选项上下滑：橙色亮条跟手，勾（选中）留在原位；松开才换勾并持久化
//   · 松开后停 360ms，再沿原路 easeInOutCubic 缩回胶囊（440ms）
//   · 点面板外（暗幕）取消，不改变选择；重开保留选择
import React, {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {
  Animated, Easing, LayoutChangeEvent, PanResponder, Pressable, StyleSheet, Text, View,
} from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import {BlurView} from '@react-native-community/blur';
import {useTheme} from './ThemeContext';
import {setLiquidPaused} from './liquid';
import {tick} from './haptics';

export interface QualityOption { tag: string; label: string; sub: string; }
export const QUALITY_OPTIONS: QualityOption[] = [
  {tag: '4K', label: '4K 原画', sub: '原始码率 · 体积最大'},
  {tag: '2K', label: '2K 超清', sub: '接近原始画质'},
  {tag: 'FHD', label: '1080P 高清', sub: '体积与画质均衡'},
  {tag: 'HD', label: '720P 标清', sub: '更省流量'},
  {tag: 'SD', label: '480P 省流', sub: '最小体积'},
];

const QKEY = 'csw_quality_v1';
const CAP_W = 146, CAP_H = 40, CAP_RIGHT = 16, CAP_BOTTOM = 92;
const MENU_W = 288, MENU_H = 352;
const PAD_TOP = 16, PAD_H = 12, PAD_BOTTOM = 12;
const HEAD_H = 40, HEAD_MB = 8;
const ROW_H = 54, ROW_GAP = 4, STRIDE = ROW_H + ROW_GAP; // 58
const MAX_TOP = (QUALITY_OPTIONS.length - 1) * STRIDE;   // 232
const OPEN_MS = 560, PAUSE_MS = 360, CLOSE_MS = 440;
const ORANGE = '#FF7A1F';

type MenuState = 'closed' | 'opening' | 'open' | 'choosing' | 'pending' | 'closing';

export default function GlassSelectMenu() {
  const {theme: t} = useTheme();
  const dark = !!t.dark;
  const [size, setSize] = useState({w: 0, h: 0});
  const [menuState, setMenuState] = useState<MenuState>('closed');
  const stateRef = useRef<MenuState>('closed');
  const [selected, setSelected] = useState(0);
  const selectedRef = useRef(0);
  const [candidate, setCandidate] = useState(0);
  const candidateRef = useRef(0);

  const prog = useRef(new Animated.Value(0)).current;
  // 透明度/选项入场走原生驱动（不占 JS 线程）；prog 只负责几何（固定尺寸内容，无重排）
  const uiO = useRef(new Animated.Value(0)).current;
  // 点按缩小再放大：闭合胶囊按压缩放
  const pressScale = useRef(new Animated.Value(1)).current;
  const hlY = useRef(new Animated.Value(0)).current;
  const hlO = useRef(new Animated.Value(0)).current;
  // 滑动微回弹：跟手漂移 + 松手轻弹回行位（无水滴、无拖尾）
  const hlSpring = useRef(new Animated.Value(0)).current;
  const optVals = useRef(QUALITY_OPTIONS.map(() => new Animated.Value(0))).current;

  const optionsRef = useRef<View>(null);
  // 选项列表在窗口中的 Y 坐标（展开态）。提前量好并缓存，grant 时同步算候选行，
  // 不等异步 measureInWindow —— 否则按下即抬起时，松手用的还是旧候选（§6.7）。
  const listTopRef = useRef<number | null>(null);
  const pendingTimerRef = useRef<any>(null);
  const lastPosYRef = useRef(0);

  // --- persisted selection ---
  useEffect(() => {
    AsyncStorage.getItem(QKEY).then((v) => {
      if (v == null) return;
      const n = parseInt(v, 10);
      if (Number.isInteger(n) && n >= 0 && n < QUALITY_OPTIONS.length) {
        selectedRef.current = n;
        candidateRef.current = n;
        setSelected(n);
        setCandidate(n);
      }
    }).catch(() => {});
    return () => {
      if (pendingTimerRef.current) clearTimeout(pendingTimerRef.current);
      setLiquidPaused(false);
    };
  }, []);

  const setMenu = useCallback((s: MenuState) => {
    stateRef.current = s;
    setMenuState(s);
  }, []);

  const runClose = useCallback(() => {
    const st = stateRef.current;
    if (st === 'closed' || st === 'closing') return;
    setMenu('closing');
    hlO.setValue(0);
    Animated.timing(uiO, {
      toValue: 0, duration: CLOSE_MS, easing: Easing.inOut(Easing.cubic), useNativeDriver: true,
    }).start();
    Animated.timing(prog, {
      toValue: 0, duration: CLOSE_MS, easing: Easing.inOut(Easing.cubic), useNativeDriver: false,
    }).start(({finished}) => {
      if (finished && stateRef.current === 'closing') {
        setMenu('closed');
        optVals.forEach((v) => v.setValue(0));
        uiO.setValue(0);
        setLiquidPaused(false);
        candidateRef.current = selectedRef.current;
        setCandidate(selectedRef.current);
      }
    });
  }, [hlO, optVals, prog, setMenu, uiO]);

  const closeMenu = useCallback(() => {
    const st = stateRef.current;
    if (st !== 'open' && st !== 'pending') return;
    if (pendingTimerRef.current) { clearTimeout(pendingTimerRef.current); pendingTimerRef.current = null; }
    candidateRef.current = selectedRef.current;
    setCandidate(selectedRef.current);
    runClose();
  }, [runClose]);

  const cancelMenu = useCallback(() => {
    if (stateRef.current !== 'open') return;
    candidateRef.current = selectedRef.current;
    setCandidate(selectedRef.current);
    runClose();
  }, [runClose]);

  const openMenu = useCallback(() => {
    if (stateRef.current !== 'closed') return;
    setMenu('opening');
    setLiquidPaused(true);
    candidateRef.current = selectedRef.current;
    setCandidate(selectedRef.current);
    hlO.setValue(0);
    optVals.forEach((v) => v.setValue(0));
    tick(8);
    // 点按先微微缩小，再顺滑放大并撑开面板
    Animated.sequence([
      Animated.timing(pressScale, {toValue: 0.93, duration: 100, easing: Easing.out(Easing.quad), useNativeDriver: false}),
      Animated.spring(pressScale, {toValue: 1, useNativeDriver: false, speed: 22, bounciness: 7}),
    ]).start();
    Animated.timing(uiO, {
      toValue: 1, duration: OPEN_MS, easing: Easing.out(Easing.cubic), useNativeDriver: true,
    }).start();
    Animated.timing(prog, {
      toValue: 1, duration: OPEN_MS, easing: Easing.out(Easing.back(1.1)), useNativeDriver: false,
    }).start(({finished}) => {
      if (finished && stateRef.current === 'opening') setMenu('open');
    });
    // 选项从下往上依次浮现：最底部（index 4）最先
    const order = [4, 3, 2, 1, 0];
    Animated.sequence([
      Animated.delay(110),
      Animated.stagger(50, order.map((i) => Animated.timing(optVals[i], {
        toValue: 1, duration: 320, easing: Easing.out(Easing.cubic), useNativeDriver: true,
      }))),
    ]).start();
  }, [hlO, optVals, pressScale, prog, setMenu, uiO]);

  // --- choosing: 亮条跟手 ---
  const updateFromWindowY = useCallback((winY: number) => {
    const listTop = listTopRef.current;
    if (listTop == null) return;
    const local = winY - listTop;
    const top = Math.max(0, Math.min(MAX_TOP, local - ROW_H / 2));
    // 用亮条位置差算速度（grant 与 move 的坐标系一致），避免坐标混算导致速度≈0
    const dy = top - lastPosYRef.current;
    hlSpring.setValue(Math.max(-6, Math.min(6, dy * 0.18)));
    lastPosYRef.current = top;
    hlY.setValue(top);
    const idx = Math.max(0, Math.min(QUALITY_OPTIONS.length - 1, Math.round(top / STRIDE)));
    if (idx !== candidateRef.current) {
      candidateRef.current = idx;
      setCandidate(idx);
      tick(5);
    }
  }, [hlSpring, hlY]);

  // 预先量选项列表的窗口 Y 并缓存，只在几何静止的两种状态写入：
  //   · 闭合态量到的是 capTop + 面板内偏移，减去 (MENU_H - CAP_H) 即展开后的位置；
  //   · 展开态（open / choosing / pending 几何一致）直接采用测量值。
  // 动画中间态的测量结果一律丢弃，避免把过渡位置当成展开位置。
  const measureListTop = useCallback((whenOpen: boolean) => {
    const node: any = optionsRef.current;
    if (!node || typeof node.measureInWindow !== 'function') return;
    const stateAtRequest = stateRef.current;
    node.measureInWindow((_x: number, y: number) => {
      if (!Number.isFinite(y)) return;
      const st = stateRef.current;
      if (whenOpen) {
        if (st === 'open' || st === 'choosing' || st === 'pending') listTopRef.current = y;
      } else if (stateAtRequest === 'closed' && st === 'closed') {
        listTopRef.current = y - (MENU_H - CAP_H);
      }
    });
  }, []);

  // 闭合时就预热缓存（首次点开前已就绪）；展开到位、或展开中尺寸变化时再校准一次。
  useEffect(() => {
    if (size.w <= 0 || size.h <= 0) return;
    if (menuState === 'open') measureListTop(true);
    else if (menuState === 'closed') measureListTop(false);
  }, [menuState, size.w, size.h, measureListTop]);

  const finishChoosing = useCallback(() => {
    if (stateRef.current !== 'choosing') return;
    const idx = candidateRef.current;
    const changed = idx !== selectedRef.current;
    selectedRef.current = idx;
    setSelected(idx);
    hlO.setValue(0);
    Animated.spring(hlSpring, {toValue: 0, useNativeDriver: true, speed: 26, bounciness: 9}).start();
    AsyncStorage.setItem(QKEY, String(idx)).catch(() => {});
    if (changed) tick(10);
    setMenu('pending');
    if (pendingTimerRef.current) clearTimeout(pendingTimerRef.current);
    pendingTimerRef.current = setTimeout(() => {
      pendingTimerRef.current = null;
      if (stateRef.current === 'pending') runClose();
    }, PAUSE_MS);
  }, [hlO, hlSpring, runClose, setMenu]);

  const pan = useMemo(() => PanResponder.create({
    onStartShouldSetPanResponder: () => stateRef.current === 'open',
    onMoveShouldSetPanResponder: () => stateRef.current === 'open' || stateRef.current === 'choosing',
    onPanResponderTerminationRequest: () => false,
    onPanResponderGrant: (evt, g) => {
      if (stateRef.current !== 'open') return;
      setMenu('choosing');
      const winY = (evt.nativeEvent && evt.nativeEvent.pageY) || g.y0 || 0;
      hlSpring.setValue(0);
      const cachedTop = listTopRef.current;
      if (cachedTop != null) {
        // 同步命中：按下这一帧就定位亮条与候选行，按下即抬起也能在松手时提交正确选项
        lastPosYRef.current = Math.max(0, Math.min(MAX_TOP, winY - cachedTop - ROW_H / 2));
        hlO.setValue(1);
        updateFromWindowY(winY);
      } else {
        // 兜底：缓存尚未就绪（正常流程在闭合态已预热，几乎不会走到）时仍异步测量
        const node: any = optionsRef.current;
        if (node && node.measureInWindow) {
          node.measureInWindow((_x: number, y: number) => {
            if (!Number.isFinite(y)) return;
            listTopRef.current = y;
            if (stateRef.current === 'choosing') {
              lastPosYRef.current = Math.max(0, Math.min(MAX_TOP, winY - y - ROW_H / 2));
              hlO.setValue(1);
              updateFromWindowY(winY);
            }
          });
        }
      }
      tick(6);
    },
    onPanResponderMove: (_evt, g) => {
      if (stateRef.current !== 'choosing') return;
      const y = g.moveY || (_evt.nativeEvent && _evt.nativeEvent.pageY) || 0;
      if (y > 0) updateFromWindowY(y);
    },
    onPanResponderRelease: () => finishChoosing(),
    onPanResponderTerminate: () => finishChoosing(),
  }), [finishChoosing, hlO, setMenu, updateFromWindowY]);

  const onRootLayout = useCallback((e: LayoutChangeEvent) => {
    const {width, height} = e.nativeEvent.layout;
    setSize((prev) => (Math.abs(prev.w - width) < 0.5 && Math.abs(prev.h - height) < 0.5 ? prev : {w: width, h: height}));
  }, []);

  const C = dark ? {
    baseBg: 'rgba(28,42,58,.24)', border: 'rgba(255,255,255,.42)',
    veilBg: 'rgba(255,255,255,.08)',   // 清透折光层（深色态轻提亮）
    edgeHi: 'rgba(255,255,255,.50)',
    topHi: 'rgba(255,255,255,.85)', sideHi: 'rgba(255,255,255,.45)',
    hlBg: 'rgba(255,255,255,.16)', hlBorder: 'rgba(255,255,255,.55)', hlHi: 'rgba(255,255,255,.75)',
    pillK: '#A9C0D5', pillV: '#F5FBFF', pillIcon: '#FFFFFF', chev: '#9AB4CB',
    kicker: '#FFA34D', title: '#F4FBFF', tipText: '#C4D6E6', tipBg: 'rgba(255,255,255,.08)', tipBorder: 'rgba(255,255,255,.16)',
    rowTitle: '#EDF8FF', rowSub: '#A6BED3', tagBg: 'rgba(255,255,255,.10)', tagBorder: 'rgba(255,255,255,.17)', tagText: '#FFB27A',
    checkBorder: 'rgba(255,255,255,.30)', hlText: '#FFA24C', hlSub: '#E9A978',
  } : {
    // 真正半透明玻璃：底色 16% + 50% 清透遮罩，透出约 42% 背景，配合 BlurView 呈现磨砂层次
    baseBg: 'rgba(255,255,255,.16)', border: 'rgba(255,255,255,.82)',
    veilBg: 'rgba(255,255,255,.44)',   // 清透玻璃折光遮罩
    edgeHi: 'rgba(255,255,255,.92)',
    topHi: 'rgba(255,255,255,1)', sideHi: 'rgba(255,255,255,.72)',
    hlBg: 'rgba(255,255,255,.68)', hlBorder: 'rgba(120,132,148,.32)', hlHi: 'rgba(255,255,255,1)',
    pillK: '#6A7E95', pillV: '#14263D', pillIcon: '#FFFFFF', chev: '#536A84',
    kicker: '#E86A0C', title: '#14263D', tipText: '#2D4C6A', tipBg: 'rgba(255,255,255,.50)', tipBorder: 'rgba(255,255,255,.78)',
    rowTitle: '#15273F', rowSub: '#5F7289', tagBg: 'rgba(255,255,255,.58)', tagBorder: 'rgba(255,255,255,.86)', tagText: '#B85C08',
    checkBorder: 'rgba(40,48,58,.20)', hlText: '#E8620A', hlSub: '#C6752E',
  };

  const ready = size.w > 0 && size.h > 0;
  const capLeft = size.w - CAP_RIGHT - CAP_W;
  const capTop = size.h - CAP_BOTTOM - CAP_H;
  const panelLeft = Math.max(8, size.w - CAP_RIGHT - MENU_W);
  const panelTop = size.h - CAP_BOTTOM - MENU_H;

  const scrimO = uiO;
  const pillO = uiO.interpolate({inputRange: [0, 0.20], outputRange: [1, 0], extrapolate: 'clamp'});
  const panelO = uiO.interpolate({inputRange: [0, 0.30, 0.60, 1], outputRange: [0, 0, 0.55, 1], extrapolate: 'clamp'});

  const geom = ready ? {
    left: prog.interpolate({inputRange: [0, 1], outputRange: [capLeft, panelLeft]}),
    top: prog.interpolate({inputRange: [0, 1], outputRange: [capTop, panelTop]}),
    width: prog.interpolate({inputRange: [0, 1], outputRange: [CAP_W, MENU_W]}),
    height: prog.interpolate({inputRange: [0, 1], outputRange: [CAP_H, MENU_H]}),
    borderRadius: prog.interpolate({inputRange: [0, 1], outputRange: [20, 30]}),
  } : null;

  const scrimActive = menuState !== 'closed';
  const choosing = menuState === 'choosing';
  const showVeil = true;

  return (
    <View pointerEvents="box-none" style={s.root} onLayout={onRootLayout}>
      {/* 暗幕：点面板外取消 */}
      <Animated.View
        pointerEvents={scrimActive ? 'auto' : 'none'}
        style={[StyleSheet.absoluteFill, {opacity: scrimO, zIndex: 1}]}
        onStartShouldSetResponder={() => stateRef.current === 'open' || stateRef.current === 'opening' || stateRef.current === 'closing'}
        onResponderRelease={() => { if (stateRef.current === 'open') cancelMenu(); }}>
        {menuState === 'open' ? (
          <BlurView
            style={StyleSheet.absoluteFill}
            blurType={dark ? 'dark' : 'light'}
            blurAmount={16}
            autoUpdate={false}
            reducedTransparencyFallbackColor={dark ? 'rgba(2,8,16,.96)' : 'rgba(255,255,255,.94)'}
          />
        ) : null}
        <View style={[StyleSheet.absoluteFill, {backgroundColor: dark ? 'rgba(2,8,16,.64)' : 'rgba(4,13,28,.56)'}]} />
      </Animated.View>

      {ready && geom ? (
        <>
        {menuState === 'closed' ? (
          <View pointerEvents="none" style={[s.capShadow, {
            left: capLeft, top: capTop, width: CAP_W, height: CAP_H,
            backgroundColor: dark ? 'rgba(0,0,0,0)' : 'rgba(255,255,255,0)',
          }]} />
        ) : null}
        <Animated.View style={[s.glass, menuState === 'closed' ? {transform: [{scale: pressScale}]} : null, {
          left: geom.left, top: geom.top, width: geom.width, height: geom.height,
          // 展开态暗幕已把背景压暗，面板用高不透明中性白避免被染灰；胶囊保持半透明磨砂
          borderRadius: geom.borderRadius,
          backgroundColor: dark ? 'rgba(32,44,58,.92)' : 'rgba(250,251,252,.92)',
          borderColor: C.border,
        }]}>
          {/* 闭合胶囊：小半径静态模糊让玻璃真正透出背景；展开态由暗幕模糊负责，不重复叠加 */}
          {menuState === 'closed' ? (
          <BlurView
            style={StyleSheet.absoluteFill}
            blurType={dark ? 'dark' : 'light'}
            blurAmount={10}
            autoUpdate={false}
            reducedTransparencyFallbackColor={dark ? 'rgba(20,30,40,.45)' : 'rgba(255,255,255,.45)'}
          />
          ) : null}
          {/* 清透玻璃遮罩：胶囊上叠 50% 折光，展开态用同白度轻折光，不染灰 */}
          {showVeil ? (
            <View pointerEvents="none" style={[StyleSheet.absoluteFill, {
              backgroundColor: menuState === 'closed' ? 'rgba(255,255,255,.50)' : C.veilBg,
            }]} />
          ) : null}
          {/* 边缘细亮光：一整圈内缘细亮线 + 顶部/右缘高光 */}
          <Animated.View pointerEvents="none" style={[StyleSheet.absoluteFill, {
            borderRadius: geom.borderRadius, borderWidth: 1, borderColor: C.edgeHi,
          }]} />
          <View pointerEvents="none" style={[s.topHi, {backgroundColor: C.topHi}]} />
          <View pointerEvents="none" style={[s.sideHi, {backgroundColor: C.sideHi}]} />

          {/* 胶囊内容（闭合态） */}
          <Animated.View pointerEvents="none" style={[s.pill, {opacity: pillO}]}>
            <View style={s.pillIco}><Text style={[s.pillIcoTxt, {color: C.pillIcon}]}>◈</Text></View>
            <View style={s.pillCol}>
              <Text style={[s.pillK, {color: C.pillK}]}>默认画质</Text>
              <Text style={[s.pillV, {color: C.pillV}]} numberOfLines={1}>{QUALITY_OPTIONS[selected].label}</Text>
            </View>
            <Text style={[s.pillChev, {color: C.chev}]}>⌃</Text>
          </Animated.View>

          {/* 面板内容（展开态） */}
          <Animated.View pointerEvents="box-none" style={[s.panel, {opacity: panelO}]}>
            <View pointerEvents="none" style={s.panelHead}>
              <View>
                <Text style={[s.panelKicker, {color: C.kicker}]}>DEFAULT QUALITY</Text>
                <Text style={[s.panelTitle, {color: C.title}]}>选择默认画质</Text>
              </View>
              <View style={[s.panelTip, {backgroundColor: C.tipBg, borderColor: C.tipBorder}]}>
                <Text style={[s.panelTipTxt, {color: C.tipText}]}>按住上下滑 · 松开才选</Text>
              </View>
            </View>

            <View
              ref={optionsRef}
              collapsable={false}
              {...pan.panHandlers}
              style={s.options}>
              {/* 清透玻璃选项条：无橙色、无水滴；跟手滑动 + 松手轻微弹性回弹 */}
              <Animated.View pointerEvents="none" style={[s.hlBar, s.hlShadow, {
                opacity: hlO,
                transform: [{translateY: hlY}, {translateY: hlSpring}],
              }]}>
                <View style={[StyleSheet.absoluteFill, s.hlBody, {backgroundColor: C.hlBg, borderColor: C.hlBorder, borderWidth: 1, borderRadius: 16}]} />
              </Animated.View>

              {QUALITY_OPTIONS.map((o, i) => {
                const hovered = choosing && candidate === i;
                const checked = selected === i;
                const v = optVals[i];
                const rowOpacity = v.interpolate({inputRange: [0, 1], outputRange: [0, 1], extrapolate: 'clamp'});
                const rowTY = v.interpolate({inputRange: [0, 1], outputRange: [16, 0], extrapolate: 'clamp'});
                const rowScale = v.interpolate({inputRange: [0, 1], outputRange: [0.97, 1], extrapolate: 'clamp'});
                return (
                  <Animated.View
                    key={o.label}
                    style={[s.opt, {marginBottom: i < QUALITY_OPTIONS.length - 1 ? ROW_GAP : 0,
                      opacity: rowOpacity, transform: [{translateY: rowTY}, {scale: rowScale}]}]}>
                    <View style={[s.tag, {
                      backgroundColor: hovered ? 'rgba(255,255,255,.30)' : C.tagBg,
                      borderColor: hovered ? C.hlBorder : C.tagBorder,
                    }]}>
                      <Text style={[s.tagTxt, {color: hovered ? C.hlText : C.tagText, transform: [{scale: hovered ? 1.08 : 1}]}]}>{o.tag}</Text>
                    </View>
                    <View style={s.optText}>
                      <Text style={[s.optTitle, {color: hovered ? C.hlText : C.rowTitle, transform: [{scale: hovered ? 1.06 : 1}]}]}>{o.label}</Text>
                      <Text style={[s.optSub, {color: hovered ? C.hlSub : C.rowSub, transform: [{scale: hovered ? 1.04 : 1}]}]}>{o.sub}</Text>
                    </View>
                    <View style={[s.check, {
                      borderColor: checked ? 'transparent' : (hovered ? 'rgba(255,255,255,.65)' : C.checkBorder),
                      backgroundColor: checked ? ORANGE : (hovered ? 'rgba(255,255,255,.42)' : 'transparent'),
                    }]}>
                      <Text style={[s.checkTxt, {color: checked ? '#FFFFFF' : (hovered ? C.hlText : 'transparent')}]}>✓</Text>
                    </View>
                  </Animated.View>
                );
              })}
            </View>
          </Animated.View>

          {/* 点击胶囊打开（仅在闭合态存在，保证面板里的选项可滑动） */}
          {menuState === 'closed' ? (
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="选择默认画质"
              style={StyleSheet.absoluteFill}
              onPressIn={openMenu}
            />
          ) : null}
        </Animated.View>
        </>
      ) : null}
    </View>
  );
}

const s = StyleSheet.create({
  root: {position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, zIndex: 90},
  capShadow: {position: 'absolute', zIndex: 1, borderRadius: 22, elevation: 8,
    shadowColor: '#000000', shadowOpacity: 0.14, shadowRadius: 18, shadowOffset: {width: 0, height: 8}},
  glass: {position: 'absolute', zIndex: 2, overflow: 'hidden', borderWidth: 1},
  topHi: {position: 'absolute', top: 0, left: 16, right: 16, height: 1, borderRadius: 1},
  sideHi: {position: 'absolute', right: 0, top: 16, bottom: 16, width: 1, borderRadius: 1},

  /* 内容固定尺寸：玻璃几何每帧变化时内容不重排（由外层 overflow:hidden 裁剪） */
  pill: {position: 'absolute', top: 0, left: 0, width: CAP_W, height: CAP_H, flexDirection: 'row', alignItems: 'center', paddingHorizontal: 13},
  pillIco: {width: 22, height: 22, borderRadius: 8, alignItems: 'center', justifyContent: 'center', backgroundColor: ORANGE,
    shadowColor: ORANGE, shadowOpacity: 0.55, shadowRadius: 8, shadowOffset: {width: 0, height: 3}, elevation: 3},
  pillIcoTxt: {fontSize: 11, fontWeight: '900', lineHeight: 14},
  pillCol: {flex: 1, marginLeft: 8, justifyContent: 'center'},
  pillK: {fontSize: 8.5, fontWeight: '800', letterSpacing: 0.8, lineHeight: 11},
  pillV: {fontSize: 13, fontWeight: '800', lineHeight: 17, marginTop: 1},
  pillChev: {fontSize: 17, fontWeight: '700', marginLeft: 4, marginTop: -2},

  panel: {position: 'absolute', top: 0, left: 0, width: MENU_W, height: MENU_H, paddingTop: PAD_TOP, paddingHorizontal: PAD_H, paddingBottom: PAD_BOTTOM},
  panelHead: {height: HEAD_H, marginBottom: HEAD_MB, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 4},
  panelKicker: {fontSize: 8.5, fontWeight: '900', letterSpacing: 1.6, lineHeight: 11},
  panelTitle: {fontSize: 16, fontWeight: '800', letterSpacing: -0.2, lineHeight: 21, marginTop: 2},
  panelTip: {borderWidth: 1, borderRadius: 99, paddingHorizontal: 9, paddingVertical: 5},
  panelTipTxt: {fontSize: 9, fontWeight: '800', lineHeight: 12},

  options: {height: 5 * ROW_H + 4 * ROW_GAP, position: 'relative'},
  hlBar: {position: 'absolute', left: 0, right: 0, top: 0, height: ROW_H},
  hlBody: {borderRadius: 16, overflow: 'hidden'},
  hlShadow: {shadowColor: '#4A5A70', shadowOpacity: 0.10, shadowRadius: 10, shadowOffset: {width: 0, height: 3}},
  opt: {height: ROW_H, flexDirection: 'row', alignItems: 'center', paddingHorizontal: 12, borderRadius: 16},
  tag: {width: 34, height: 24, borderRadius: 8, borderWidth: 1, alignItems: 'center', justifyContent: 'center'},
  tagTxt: {fontSize: 9, fontWeight: '900', letterSpacing: 0.2, lineHeight: 12},
  optText: {flex: 1, marginLeft: 10, justifyContent: 'center'},
  optTitle: {fontSize: 13.5, fontWeight: '800', letterSpacing: -0.1, lineHeight: 18, transformOrigin: 'left center'},
  optSub: {fontSize: 9.5, fontWeight: '600', lineHeight: 13, marginTop: 1},
  check: {width: 22, height: 22, borderRadius: 11, borderWidth: 1.5, alignItems: 'center', justifyContent: 'center', marginLeft: 8},
  checkTxt: {fontSize: 11, fontWeight: '900', lineHeight: 14},
});
