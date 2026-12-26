// ActionProgressButton.tsx —— 转存 / 追更加载按钮（三段式）
// 1) 点击：文字淡出，按钮宽度约 300ms 收缩成圆形
// 2) 加载：圆形内旋转加载圆环（异步任务进行中）
// 3) 完成：成功变绿并画出对勾；失败变红并打出 X；停 1 秒后恢复原始文字与宽度
//    失败时由调用方 toast 报错。
import React, {useCallback, useEffect, useRef, useState} from 'react';
import {Animated, Easing, StyleSheet, Text, View} from 'react-native';
import {useTheme} from './ThemeContext';
import {tick} from './haptics';

type Phase = 'idle' | 'shrinking' | 'loading' | 'success' | 'fail' | 'restoring';

interface Props {
  title: string;
  task: () => Promise<any>;
  compact?: boolean;
  doneHoldMs?: number;
  shrinkMs?: number;
}

const CIRCLE = 34;
const CIRCLE_COMPACT = 30;

export default function ActionProgressButton({title, task, compact = false, doneHoldMs = 1000, shrinkMs = 300}: Props) {
  const {theme: t} = useTheme();
  const dark = !!t.dark;
  const circle = compact ? CIRCLE_COMPACT : CIRCLE;
  const startW = compact ? 68 : 108;
  const startH = compact ? 34 : 38;

  const [phase, setPhase] = useState<Phase>('idle');
  const phaseRef = useRef<Phase>('idle');
  const mounted = useRef(true);
  const timers = useRef<any[]>([]);
  const width = useRef(new Animated.Value(startW)).current;
  const height = useRef(new Animated.Value(startH)).current;
  const radius = useRef(new Animated.Value(startH / 2)).current;
  const labelO = useRef(new Animated.Value(1)).current;
  const spinnerO = useRef(new Animated.Value(0)).current;
  const spinnerSpin = useRef(new Animated.Value(0)).current;
  const bg = useRef(new Animated.Value(0)).current; // 0 原始 → 1 绿色
  const [tone, setTone] = useState<'ok' | 'fail'>('ok');
  const checkO = useRef(new Animated.Value(0)).current;
  const checkDraw = useRef(new Animated.Value(0)).current; // 0..1 对勾描出
  const crossO = useRef(new Animated.Value(0)).current;
  const crossDraw = useRef(new Animated.Value(0)).current; // 0..1 X 描出

  const setP = useCallback((p: Phase) => { phaseRef.current = p; setPhase(p); }, []);
  const addTimer = (fn: () => void, ms: number) => {
    timers.current.push(setTimeout(fn, ms));
  };
  const clearTimers = () => { timers.current.forEach(clearTimeout); timers.current = []; };

  useEffect(() => () => { mounted.current = false; clearTimers(); }, []);

  // 加载圆环持续旋转（原生驱动）
  useEffect(() => {
    if (phase === 'loading') {
      spinnerSpin.setValue(0);
      Animated.loop(Animated.timing(spinnerSpin, {
        toValue: 1, duration: 850, easing: Easing.linear, useNativeDriver: true,
      })).start();
    } else {
      spinnerSpin.stopAnimation();
    }
  }, [phase, spinnerSpin]);

  const restore = useCallback(() => {
    setP('restoring');
    Animated.parallel([
      Animated.timing(width, {toValue: startW, duration: 300, easing: Easing.out(Easing.cubic), useNativeDriver: false}),
      Animated.timing(height, {toValue: startH, duration: 300, easing: Easing.out(Easing.cubic), useNativeDriver: false}),
      Animated.timing(radius, {toValue: startH / 2, duration: 300, easing: Easing.out(Easing.cubic), useNativeDriver: false}),
      Animated.timing(labelO, {toValue: 1, duration: 220, useNativeDriver: true}),
      Animated.timing(spinnerO, {toValue: 0, duration: 120, useNativeDriver: true}),
      Animated.timing(checkO, {toValue: 0, duration: 160, useNativeDriver: true}),
      Animated.timing(crossO, {toValue: 0, duration: 160, useNativeDriver: true}),
      Animated.timing(bg, {toValue: 0, duration: 260, useNativeDriver: false}),
    ]).start(({finished}) => {
      if (finished && mounted.current) {
        checkDraw.setValue(0);
        crossDraw.setValue(0);
        setTone('ok');
        setP('idle');
      }
    });
  }, [bg, checkDraw, checkO, crossDraw, crossO, height, labelO, radius, setP, spinnerO, startH, startW, width]);

  const press = useCallback(() => {
    if (phaseRef.current !== 'idle') return;
    tick(8);
    setP('shrinking');
    // 第一段：文字淡出 + 宽高约 300ms 一起收到圆形（真正圆，非椭圆）
    Animated.parallel([
      Animated.timing(labelO, {toValue: 0, duration: 140, useNativeDriver: true}),
      Animated.timing(width, {toValue: circle, duration: shrinkMs, easing: Easing.inOut(Easing.cubic), useNativeDriver: false}),
      Animated.timing(height, {toValue: circle, duration: shrinkMs, easing: Easing.inOut(Easing.cubic), useNativeDriver: false}),
      Animated.timing(radius, {toValue: circle / 2, duration: shrinkMs, easing: Easing.inOut(Easing.cubic), useNativeDriver: false}),
    ]).start();

    // 三段式状态机（与 action-progress-button.html 同序）：
    // 收缩结束即进入「加载」并持续旋转；任务结束后成功→绿色对勾，失败→红色 X。
    let taskDone = false;
    let taskOk = false;
    let loadingAt = 0;
    let resultScheduled = false;
    const MIN_SPIN_MS = 340;

    const startResult = () => {
      if (!mounted.current || phaseRef.current !== 'loading') return;
      const ok = taskOk;
      setTone(ok ? 'ok' : 'fail');
      setP(ok ? 'success' : 'fail');
      Animated.timing(bg, {toValue: 1, duration: 220, useNativeDriver: false}).start();
      Animated.timing(spinnerO, {toValue: 0, duration: 120, useNativeDriver: true}).start();
      if (ok) {
        checkO.setValue(1);
        checkDraw.setValue(0);
        Animated.timing(checkDraw, {toValue: 1, duration: 320, easing: Easing.out(Easing.cubic), useNativeDriver: false}).start();
      } else {
        crossO.setValue(1);
        crossDraw.setValue(0);
        Animated.timing(crossDraw, {toValue: 1, duration: 320, easing: Easing.out(Easing.cubic), useNativeDriver: false}).start();
      }
      addTimer(() => {
        if (mounted.current && (phaseRef.current === 'success' || phaseRef.current === 'fail')) restore();
      }, doneHoldMs);
    };

    const maybeResult = () => {
      if (!taskDone || resultScheduled) return;
      if (phaseRef.current !== 'loading') return;
      resultScheduled = true;
      const remain = Math.max(0, MIN_SPIN_MS - (Date.now() - loadingAt));
      addTimer(() => {
        if (mounted.current && phaseRef.current === 'loading') startResult();
      }, remain);
    };

    // 收缩结束（约 300ms）立即进入第二段：加载圆环在任务进行中持续旋转
    addTimer(() => {
      if (!mounted.current || phaseRef.current !== 'shrinking') return;
      setP('loading');
      loadingAt = Date.now();
      Animated.timing(spinnerO, {toValue: 1, duration: 100, useNativeDriver: true}).start();
      maybeResult();
    }, shrinkMs);

    // 真正的异步任务：点击即启动，不阻塞加载环出现
    let job: Promise<any>;
    try { job = task(); } catch (e) { job = Promise.reject(e); }
    job.then(() => {
      if (!mounted.current) return;
      taskDone = true; taskOk = true;
      maybeResult();
    }).catch(() => {
      if (!mounted.current) return;
      taskDone = true; taskOk = false;
      maybeResult();
    });
  }, [bg, checkDraw, checkO, circle, crossDraw, crossO, doneHoldMs, height, labelO, radius, restore, setP, shrinkMs, spinnerO, task, width]);

  const resultColor = tone === 'fail' ? '#E5484D' : '#1FA971';
  const bgColor = bg.interpolate({
    inputRange: [0, 1],
    outputRange: [
      dark ? 'rgba(255,164,90,.14)' : 'rgba(232,106,12,.10)',
      resultColor,
    ],
  });
  const borderColor = bg.interpolate({
    inputRange: [0, 1],
    outputRange: [dark ? 'rgba(255,183,122,.30)' : 'rgba(232,106,12,.26)', resultColor],
  });
  const spinStyle = {
    transform: [{rotate: spinnerSpin.interpolate({inputRange: [0, 1], outputRange: ['0deg', '360deg']})}],
  };
  // 对勾两段笔划：从左端锚点向右「画出」（scaleX 0→1），短边先画，长边随后
  const shortScale = checkDraw.interpolate({inputRange: [0, 0.45], outputRange: [0, 1], extrapolate: 'clamp'});
  const longScale = checkDraw.interpolate({inputRange: [0.35, 1], outputRange: [0, 1], extrapolate: 'clamp'});
  // X：两条对角笔画从中心向两端「打出」
  const xShortScale = crossDraw.interpolate({inputRange: [0, 0.6], outputRange: [0, 1], extrapolate: 'clamp'});
  const xLongScale = crossDraw.interpolate({inputRange: [0.35, 1], outputRange: [0, 1], extrapolate: 'clamp'});

  return (
    <View style={s.wrap}>
      <Animated.View style={[
        s.btn,
        {width, height, borderRadius: radius, backgroundColor: bgColor, borderColor},
      ]}>
        <Animated.View pointerEvents="none" style={[s.labelWrap, {opacity: labelO}]}>
          <Text style={[s.label, {color: t.accent, fontSize: compact ? 12 : 13}]}>{title}</Text>
        </Animated.View>

        {/* 第二段：旋转加载圆环（常驻，靠 opacity 显隐，还原可淡出） */}
        <Animated.View pointerEvents="none" style={[s.center, spinStyle, {opacity: spinnerO}]}>
          <View style={[s.ring, {
            borderColor: dark ? 'rgba(255,183,122,.24)' : 'rgba(232,106,12,.22)',
            borderTopColor: dark ? '#FF9F4A' : t.accent,
          }]} />
        </Animated.View>

        {/* 第三段 · 成功：绿色背景上描出对勾 */}
        <Animated.View pointerEvents="none" style={[s.checkWrap, {opacity: checkO, transform: [{scale: compact ? 0.86 : 1}]}]}>
          <Animated.View style={[s.checkShort, {transform: [{rotate: '45deg'}, {scaleX: shortScale}], transformOrigin: 'left center'}]} />
          <Animated.View style={[s.checkLong, {transform: [{rotate: '-45deg'}, {scaleX: longScale}], transformOrigin: 'left center'}]} />
        </Animated.View>

        {/* 第三段 · 失败：红色背景上打出 X */}
        <Animated.View pointerEvents="none" style={[s.checkWrap, {opacity: crossO, transform: [{scale: compact ? 0.86 : 1}]}]}>
          <Animated.View style={[s.crossBar, {transform: [{rotate: '45deg'}, {scaleX: xShortScale}]}]} />
          <Animated.View style={[s.crossBar, {transform: [{rotate: '-45deg'}, {scaleX: xLongScale}]}]} />
        </Animated.View>
      </Animated.View>

      {/* 独立点击热区，不随几何动画重建 */}
      <Animated.View
        accessible accessibilityRole="button" accessibilityLabel={title}
        onTouchEnd={press}
        style={[StyleSheet.absoluteFill, {borderRadius: startH / 2}]}
      />
    </View>
  );
}

const s = StyleSheet.create({
  wrap: {position: 'relative', alignItems: 'center', justifyContent: 'center'},
  btn: {borderWidth: 1, alignItems: 'center', justifyContent: 'center', overflow: 'hidden'},
  labelWrap: {alignItems: 'center', justifyContent: 'center'},
  label: {fontWeight: '800', letterSpacing: 0.2},
  center: {position: 'absolute', left: 0, right: 0, top: 0, bottom: 0, alignItems: 'center', justifyContent: 'center'},
  ring: {width: 18, height: 18, borderRadius: 9, borderWidth: 2.2},
  checkWrap: {position: 'absolute', left: 0, right: 0, top: 0, bottom: 0, alignItems: 'center', justifyContent: 'center'},
  // 与原型 SVG 对勾同比例（20px 图标放大到 25px，圆内居中）
  checkShort: {position: 'absolute', left: 9.7, top: 16.02, width: 6.2, height: 3, borderRadius: 1.5, backgroundColor: '#FFFFFF'},
  checkLong: {position: 'absolute', left: 14.08, top: 20.4, width: 14.4, height: 3, borderRadius: 1.5, backgroundColor: '#FFFFFF'},
  crossBar: {position: 'absolute', left: 10, top: 15.5, width: 14, height: 3, borderRadius: 1.5, backgroundColor: '#FFFFFF'},
});
