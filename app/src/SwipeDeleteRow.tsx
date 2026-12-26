// SwipeDeleteRow.tsx —— 方案 1「目录与删除平齐」（2026-12-25 用户选定）
// 结构：外层槽（overflow:hidden）内放一个 flexDirection:'row' 的滑动层：
//   [ 目录正面 (宽 = wrapW) ] [ 红删除块 (宽 = redW，height 100%) ]
// 整体 translateX(tx)。因此：
//   · 红块左缘恒等于目录右缘（兄弟节点紧贴，零计算误差）；
//   · 红块高度恒等于目录高度（同处一个 flex 行，stretch 拉满）；
//   · 红块宽度 = 当前露出距离（滑 55px 就露 55px 红），文字在红块内居中、宽不足时不显示文字不裁字；
//   · 红块 100% 不透明实色红 #E5484D；闭合时宽度 0 完全不露红。
import React, {useMemo, useRef, useState} from 'react';
import {Animated, PanResponder, Pressable, StyleSheet, Text, View} from 'react-native';
import {tick} from './haptics';

const OPEN_X = -100;
let closeCurrent: null | (() => void) = null;

export default function SwipeDeleteRow({children, onDelete, style}: {
  children: React.ReactNode; onDelete: () => void; style?: any;
}) {
  const tx = useRef(new Animated.Value(0)).current;
  const txVal = useRef(0);
  const startTx = useRef(0);
  const [wrapW, setWrapW] = useState(320);

  const redW = tx.interpolate({inputRange: [-160, 0], outputRange: [160, 0], extrapolate: 'clamp'});
  // 宽度达到约 48px 时文字完全显示（保证「删除」二字 32px 完整放下，绝不折行或切半字）
  const textOpacity = tx.interpolate({inputRange: [-50, -42], outputRange: [1, 0], extrapolate: 'clamp'});

  const snap = (to: number) => {
    txVal.current = to;
    Animated.spring(tx, {toValue: to, useNativeDriver: false, speed: 18, bounciness: 3}).start();
  };
  const close = () => snap(0);

  const pan = useMemo(() => PanResponder.create({
    onMoveShouldSetPanResponder: (_e, g) => Math.abs(g.dx) > 8 && Math.abs(g.dx) > Math.abs(g.dy) * 1.2,
    onPanResponderGrant: () => { startTx.current = txVal.current; },
    onPanResponderMove: (_e, g) => {
      let v = startTx.current + g.dx;
      if (v < OPEN_X) v = OPEN_X + (v - OPEN_X) * 0.18;   // 超 100px 橡胶阻尼（最多约 130px）
      if (v > 0) v = v * 0.12;
      txVal.current = v;
      tx.setValue(v);
    },
    onPanResponderRelease: (_e, g) => {
      const shouldOpen = txVal.current <= -48 || (g.vx < -0.35 && txVal.current < -18);
      if (shouldOpen) {
        if (closeCurrent && closeCurrent !== close) closeCurrent();
        closeCurrent = close;
        tick(8);
        snap(OPEN_X);
      } else {
        snap(0);
      }
    },
    onPanResponderTerminate: () => snap(txVal.current <= -48 ? OPEN_X : 0),
    onPanResponderTerminationRequest: () => false,
  }), [tx]);

  return (
    <View
      onLayout={e => { const w = e.nativeEvent.layout.width; if (w > 0 && Math.abs(w - wrapW) > 1) setWrapW(w); }}
      style={[s.wrap, style]}
      collapsable={false}
      {...pan.panHandlers}>
      <Animated.View style={[s.slider, {width: wrapW + 160, transform: [{translateX: tx}]}]}>
        {/* 目录正面：宽 wrapW，决定整行高度 */}
        <View style={{width: wrapW}}>
          {children}
        </View>
        {/* 红色删除控件：紧跟正面右侧，stretch 与正面等高 */}
        <Animated.View style={[s.redBox, {width: redW}]}>
          <Pressable onPress={() => { tick(8); onDelete(); }} style={s.redPress} accessibilityLabel="删除">
            <Animated.Text numberOfLines={1} style={[s.redText, {opacity: textOpacity}]}>删除</Animated.Text>
          </Pressable>
        </Animated.View>
      </Animated.View>
    </View>
  );
}

const s = StyleSheet.create({
  wrap: {overflow: 'hidden', borderRadius: 16, marginBottom: 10},
  slider: {flexDirection: 'row', alignItems: 'stretch'},
  redBox: {backgroundColor: '#E5484D', borderRadius: 12, overflow: 'hidden', alignItems: 'center', justifyContent: 'center', alignSelf: 'stretch'},
  redPress: {flex: 1, alignSelf: 'stretch', alignItems: 'center', justifyContent: 'center'},
  redText: {color: '#FFFFFF', fontSize: 15, fontWeight: '800', letterSpacing: 1.5, textAlign: 'center'},
});
