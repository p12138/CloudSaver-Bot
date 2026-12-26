// SearchLoading.tsx —— 08 搜索过场扫光 · 方案 1
// 骨架卡 3 张 + 纯亮白扫光（2 遍/循环，每遍 1150ms）；「加载ing...」8 个字符错峰上下跳（0.08s 错峰，0.64s 一轮）
import React, {useEffect, useRef} from 'react';
import {Animated, Easing, StyleSheet, Text, View} from 'react-native';
import {useTheme} from './ThemeContext';

const CHARS = ['加', '载', 'i', 'n', 'g', '.', '.', '.'];

function Char({ch, i, orange}: {ch: string; i: number; orange: boolean}) {
  const v = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    const a = Animated.loop(Animated.sequence([
      Animated.delay(i * 80),
      Animated.timing(v, {toValue: 1, duration: 640, easing: Easing.inOut(Easing.ease), useNativeDriver: true}),
    ]));
    a.start();
    return () => a.stop();
  }, [i, v]);
  const ty = v.interpolate({inputRange: [0, 0.3, 0.6, 1], outputRange: [0, -7, 0, 0]});
  const sc = v.interpolate({inputRange: [0, 0.3, 0.6, 1], outputRange: [1, 1.06, 1, 1]});
  const op = v.interpolate({inputRange: [0, 0.3, 0.6, 1], outputRange: [0.82, 1, 0.82, 0.82]});
  return (
    <Animated.Text style={[s.ch, {color: orange ? '#EF6A1A' : '#162B45', opacity: op, transform: [{translateY: ty}, {scale: sc}]}]}>
      {ch}
    </Animated.Text>
  );
}

function Glint({sweep}: {sweep: Animated.Value}) {
  const tx = sweep.interpolate({inputRange: [0, 1], outputRange: [-220, 460]});
  return (
    <Animated.View pointerEvents="none" style={[s.glint, {transform: [{translateX: tx}, {skewX: '-22deg'}]}]}>
      <View style={s.glintCore} />
    </Animated.View>
  );
}

export default function SearchLoading({visible}: {visible: boolean}) {
  if (!visible) return null;
  return <SearchLoadingInner />;
}

function SearchLoadingInner() {
  const {theme: t} = useTheme();
  const sweep = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    let alive = true;
    const run = () => {
      sweep.setValue(0);
      Animated.timing(sweep, {toValue: 1, duration: 1150, easing: Easing.inOut(Easing.quad), useNativeDriver: true})
        .start(({finished}) => { if (finished && alive) run(); });
    };
    run();
    return () => { alive = false; sweep.stopAnimation(); };
  }, [sweep]);

  return (
    <View style={StyleSheet.absoluteFill} pointerEvents="auto">
      <View style={[StyleSheet.absoluteFill, {backgroundColor: t.dark ? 'rgba(7,19,29,.35)' : 'rgba(235,243,252,.45)'}]} />

      {/* 后面被扫光的 3 张骨架卡 */}
      <View style={{paddingHorizontal: 18, paddingTop: 86}}>
        {[0, 1, 2].map(i => (
          <View key={i} style={[s.skCard, {borderColor: t.glassBorder, backgroundColor: t.panel}]}>
            <View style={[s.skThumb, {backgroundColor: t.overlay}]} />
            <View style={{flex: 1}}>
              <View style={[s.skLine, {width: '62%', backgroundColor: t.overlay}]} />
              <View style={[s.skLine, {width: '88%', backgroundColor: t.overlay, marginTop: 8}]} />
            </View>
            <Glint sweep={sweep} />
          </View>
        ))}
      </View>

      {/* 中间透明玻璃过场卡（同步同一束纯亮白扫光） */}
      <View style={s.center} pointerEvents="none">
        <View style={[s.card, {borderColor: t.glassBorder, backgroundColor: t.dark ? 'rgba(16,32,46,.80)' : 'rgba(255,255,255,.80)'}]}>
          <Text style={s.kicker}>SEARCHING</Text>
          <Text style={[s.title, {color: t.text}]}>正在搜索</Text>
          <View style={s.ingRow}>
            {CHARS.map((c, i) => <Char key={i} ch={c} i={i} orange={i >= 2} />)}
          </View>
          <View style={s.dots}>
            {[0, 1, 2].map(i => <View key={i} style={s.dot} />)}
          </View>
          <Glint sweep={sweep} />
        </View>
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  skCard: {height: 74, marginBottom: 10, borderRadius: 18, borderWidth: 1, overflow: 'hidden',
    padding: 14, flexDirection: 'row', alignItems: 'center'},
  skThumb: {width: 42, height: 42, borderRadius: 12, marginRight: 11},
  skLine: {height: 10, borderRadius: 6},
  glint: {position: 'absolute', top: -60, bottom: -60, width: 64, backgroundColor: 'rgba(255,255,255,.20)', borderRadius: 20},
  glintCore: {flex: 1, marginHorizontal: 18, backgroundColor: 'rgba(255,255,255,.72)', borderRadius: 16},
  center: {position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, alignItems: 'center', justifyContent: 'center', padding: 22},
  card: {width: 296, maxWidth: '92%', paddingTop: 26, paddingBottom: 22, paddingHorizontal: 24, borderRadius: 28,
    borderWidth: 1, alignItems: 'center', overflow: 'hidden'},
  kicker: {fontSize: 12, fontWeight: '900', letterSpacing: 1.6, color: '#C2550A'},
  title: {marginTop: 7, fontSize: 21, fontWeight: '800', letterSpacing: -0.4},
  ingRow: {flexDirection: 'row', alignItems: 'flex-end', marginTop: 16, height: 40},
  ch: {fontSize: 26, fontWeight: '900'},
  dots: {flexDirection: 'row', marginTop: 8, gap: 5},
  dot: {width: 5, height: 5, borderRadius: 3, backgroundColor: '#FF9A44', opacity: 0.55},
});
