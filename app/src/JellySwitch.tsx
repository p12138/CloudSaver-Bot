// JellySwitch.tsx —— 果冻开关（04）
// 500ms 冲底：圆点滑向另一端，途中拉长成胶囊形；到达终点回弹恢复圆形。
// 2026-12-25 修复「开关有横纹不细腻」：去掉 trackHi/trackShade 两个硬边矩形色块（y=18 硬切横线来源），
// 去掉旋钮 border/elevation 灰环与细线高光，改为纯净均匀轨道 + 纯白圆润旋钮 + 柔和阴影。
import React, {useEffect, useRef} from 'react';
import {Animated, StyleSheet, Text, TouchableOpacity, View} from 'react-native';
import {useTheme} from './ThemeContext';
import {tick} from './haptics';

const TRACK_W = 68, TRACK_H = 38, KNOB = 30, PAD = 4;
const TRAVEL = TRACK_W - PAD * 2 - KNOB; // 30
const STIFF = 300, DAMP = 19, MASS = 1;
const DURATION = 0.50;
const VNORM = 300;

interface Props {
  value: boolean;
  onChange: (v: boolean) => void;
  label?: string;
}

export default function JellySwitch({value, onChange, label}: Props) {
  const {theme: t} = useTheme();
  const dark = !!t.dark;
  const pos = useRef(new Animated.Value(value ? TRAVEL : 0)).current;
  const knobW = useRef(new Animated.Value(KNOB)).current;
  const knobH = useRef(new Animated.Value(KNOB)).current;
  const knobR = useRef(new Animated.Value(KNOB / 2)).current;
  const fillO = useRef(new Animated.Value(value ? 1 : 0)).current;

  const posRef = useRef(value ? TRAVEL : 0);
  const velRef = useRef(0);
  const targetRef = useRef(value ? TRAVEL : 0);
  const simTRef = useRef(0);
  const lastTRef = useRef(0);
  const rafRef = useRef<any>(null);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    };
  }, []);

  const stepRef = useRef<(t: number) => void>(() => {});
  stepRef.current = (now: number) => {
    rafRef.current = null;
    if (!mounted.current) return;
    if (!lastTRef.current) lastTRef.current = now;
    const dt = Math.min(0.032, (now - lastTRef.current) / 1000);
    lastTRef.current = now;
    const steps = Math.max(1, Math.ceil(dt / 0.004));
    const h = dt / steps;
    let x = posRef.current;
    let v = velRef.current;
    const target = targetRef.current;
    for (let i = 0; i < steps; i++) {
      const a = (-STIFF * (x - target) - DAMP * v) / MASS;
      v += a * h;
      x += v * h;
    }
    posRef.current = x;
    velRef.current = v;
    simTRef.current += dt;

    const n = Math.max(0, Math.min(1, Math.abs(v) / VNORM));
    pos.setValue(x);
    paintKnob(KNOB * (1 + 0.34 * n), KNOB * (1 - 0.10 * n));
    fillO.setValue(Math.max(0, Math.min(1, x / TRAVEL)));

    if (simTRef.current < DURATION) {
      rafRef.current = requestAnimationFrame(stepRef.current);
    } else {
      posRef.current = target;
      velRef.current = 0;
      pos.setValue(target);
      paintKnob(KNOB, KNOB);
      fillO.setValue(target / TRAVEL);
    }
  };

  const paintKnob = (w: number, h: number) => {
    knobW.setValue(w);
    knobH.setValue(h);
    knobR.setValue(h / 2);
  };

  useEffect(() => {
    const to = value ? TRAVEL : 0;
    if (to === targetRef.current) return;
    targetRef.current = to;
    simTRef.current = 0;
    lastTRef.current = 0;
    if (!rafRef.current) rafRef.current = requestAnimationFrame(stepRef.current);
  }, [value]);

  const offColor = dark ? '#374957' : '#C9D2DD';
  const onColor = '#1FB77B';
  const trackBg = fillO.interpolate({inputRange: [0, 1], outputRange: [offColor, onColor]});

  return (
    <TouchableOpacity
      activeOpacity={0.85}
      onPressIn={() => tick(8)}
      onPress={() => onChange(!value)}
      accessibilityRole="switch"
      accessibilityState={{checked: value}}
      accessibilityLabel={label}
      style={s.row}>
      {label ? <Text style={[s.label, {color: t.text}]}>{label}</Text> : <View />}
      <View style={s.trackWrap}>
        <Animated.View style={[s.track, {backgroundColor: trackBg}]}>
          {/* 纯色均匀轨道：无任何上下硬切色块，消除横纹 */}
          <View pointerEvents="none" style={s.knobRail}>
            <View pointerEvents="none" style={s.knobShadowRing} />
            <Animated.View style={[s.knob, {
              width: knobW, height: knobH, borderRadius: knobR,
              transform: [{translateX: pos}],
            }]} />
          </View>
        </Animated.View>
      </View>
    </TouchableOpacity>
  );
}

const s = StyleSheet.create({
  row: {flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12, paddingVertical: 4},
  label: {fontSize: 15, fontWeight: '600', flex: 1, paddingRight: 12},
  trackWrap: {width: 76, height: 48, alignItems: 'center', justifyContent: 'center', flexShrink: 0},
  track: {width: TRACK_W, height: TRACK_H, borderRadius: 19, overflow: 'hidden'},
  knobRail: {position: 'absolute', left: PAD, top: 0, bottom: 0, justifyContent: 'center'},
  knobShadowRing: {position: 'absolute', left: 0, right: 0, top: 4, bottom: 4, borderRadius: 15},
  knob: {
    backgroundColor: '#FFFFFF',
    // 不加 borderWidth / elevation（避免灰圈），只留极柔和接触阴影
    shadowColor: '#0B2A3C', shadowOpacity: 0.14, shadowRadius: 4, shadowOffset: {width: 0, height: 2},
  },
});
