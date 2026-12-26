// HoldConfirm.tsx —— 06 方向 A「长按确认」浮层
// 按下 1.5s 顺时针走满（36 段环）→ 轻震 → 红底白勾「已删除」；提前松手进度缓动退回
import React, {useEffect, useRef, useState} from 'react';
import {Animated, Easing, Modal, Pressable, StyleSheet, Text, View} from 'react-native';
import {BlurView} from '@react-native-community/blur';
import {useTheme} from './ThemeContext';
import {tick} from './haptics';

const HOLD_MS = 1500;
const SEGS = 36;
type Phase = 'idle' | 'holding' | 'rewind' | 'shaking' | 'done';

export default function HoldConfirm({visible, name, onCancel, onDone, title = '删除', desc}: {
  visible: boolean; name: string; onCancel: () => void; onDone: () => void;
  title?: string; desc?: string;
}) {
  const {theme: t} = useTheme();
  const p = useRef(new Animated.Value(0)).current;
  const pVal = useRef(0);
  const [filled, setFilled] = useState(0);
  const [phase, setPhase] = useState<Phase>('idle');
  const phaseRef = useRef<Phase>('idle');
  phaseRef.current = phase;

  useEffect(() => {
    const id = p.addListener(({value}) => {
      pVal.current = value;
      setFilled(Math.round(Math.max(0, Math.min(1, value)) * SEGS));
    });
    return () => { p.removeListener(id); };
  }, [p]);

  useEffect(() => {
    if (!visible) {
      p.stopAnimation();
      p.setValue(0);
      pVal.current = 0;
      setFilled(0);
      setPhase('idle');
    }
  }, [visible, p]);

  const finish = () => {
    setPhase('shaking');
    tick(16);
    setTimeout(() => {
      setPhase('done');
      tick(20);
      onDone();
    }, 360);
  };

  const begin = () => {
    if (phaseRef.current === 'shaking' || phaseRef.current === 'done') return;
    p.stopAnimation();
    setPhase('holding');
    Animated.timing(p, {
      toValue: 1, duration: Math.max(80, HOLD_MS * (1 - pVal.current)),
      easing: Easing.linear, useNativeDriver: false,
    }).start(({finished}) => { if (finished) finish(); });
  };

  const release = () => {
    if (phaseRef.current !== 'holding') return;
    p.stopAnimation();
    setPhase('rewind');
    Animated.timing(p, {
      toValue: 0, duration: Math.max(170, 540 * pVal.current),
      easing: Easing.out(Easing.cubic), useNativeDriver: false,
    }).start(({finished}) => { if (finished) setPhase('idle'); });
  };

  const canCancel = phase === 'idle' || phase === 'holding' || phase === 'rewind';
  const stateText = phase === 'holding' ? '继续按住…' : phase === 'rewind' ? '松手取消，进度退回'
    : phase === 'shaking' ? '已确认' : phase === 'done' ? '已删除' : '按住 1.5 秒确认删除';
  const stateColor = phase === 'holding' ? '#E86A0C' : (phase === 'shaking' || phase === 'done') ? t.danger : t.muted;

  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={() => { if (canCancel) onCancel(); }}>
      <View style={s.mask}>
        <BlurView style={StyleSheet.absoluteFill} blurType={t.dark ? 'dark' : 'light'} blurAmount={15}
          reducedTransparencyFallbackColor="rgba(12,24,40,.55)" />
        <Pressable style={StyleSheet.absoluteFill} onPress={() => { if (canCancel) onCancel(); }} />
        <View style={[s.card, {backgroundColor: t.dark ? 'rgba(16,32,46,.93)' : 'rgba(255,255,255,.93)', borderColor: t.glassBorder}]}>
          <Text style={[s.kicker, {color: t.danger}]}>确认删除</Text>
          <Text style={[s.title, {color: t.text}]}>{title}</Text>
          <View style={[s.target, {backgroundColor: t.overlay, borderColor: t.line}]}>
            <Text style={[s.targetText, {color: t.text}]} numberOfLines={1}>{name}</Text>
          </View>
          <Text style={[s.desc, {color: t.muted}]}>{desc || '文件将进入回收站。按住圆形按钮 1.5 秒确认，松手会退回。'}</Text>

          <Pressable onPressIn={begin} onPressOut={release} style={s.holdBtn} accessibilityLabel="按住 1.5 秒确认删除">
            <View pointerEvents="none" style={StyleSheet.absoluteFill}>
              {Array.from({length: SEGS}).map((_, i) => (
                <View key={i} style={[s.segWrap, {transform: [{rotate: `${i * (360 / SEGS)}deg`}]}]}>
                  <View style={[s.seg, {backgroundColor: i < filled ? '#FF7A1F' : (t.dark ? 'rgba(255,255,255,.16)' : 'rgba(232,106,12,.18)')}]} />
                </View>
              ))}
            </View>
            <View style={[s.plate, {backgroundColor: phase === 'done' || phase === 'shaking' ? '#E5484D' : (t.dark ? 'rgba(30,52,70,.92)' : 'rgba(255,255,255,.92)'), borderColor: phase === 'done' || phase === 'shaking' ? '#E5484D' : t.glassBorder}]}>
              <Text style={{fontSize: 30, color: phase === 'done' || phase === 'shaking' ? '#fff' : t.danger}}>{phase === 'done' || phase === 'shaking' ? '✓' : '🗑'}</Text>
            </View>
          </Pressable>
          <Text style={[s.state, {color: stateColor}]}>{stateText}</Text>
          <Pressable onPress={() => { if (canCancel) onCancel(); }} disabled={!canCancel}
            style={[s.cancel, {borderColor: t.line, opacity: canCancel ? 1 : 0}]}>
            <Text style={[s.cancelText, {color: t.muted}]}>取消</Text>
          </Pressable>
        </View>
      </View>
    </Modal>
  );
}

const s = StyleSheet.create({
  mask: {flex: 1, alignItems: 'center', justifyContent: 'center', padding: 22},
  card: {width: 300, maxWidth: '92%', paddingHorizontal: 22, paddingTop: 24, paddingBottom: 20, borderRadius: 30,
    borderWidth: 1, alignItems: 'center', shadowColor: '#0A1A30', shadowOpacity: 0.3, shadowRadius: 30, shadowOffset: {width: 0, height: 14}},
  kicker: {fontSize: 12, fontWeight: '900', letterSpacing: 1.4},
  title: {marginTop: 6, fontSize: 22, fontWeight: '800', letterSpacing: -0.4, textAlign: 'center'},
  target: {marginTop: 11, paddingHorizontal: 12, paddingVertical: 6, borderRadius: 999, borderWidth: 1, maxWidth: '100%'},
  targetText: {fontSize: 12, fontWeight: '800'},
  desc: {marginTop: 12, fontSize: 13, lineHeight: 21, textAlign: 'center', maxWidth: 250},
  holdBtn: {width: 104, height: 104, alignItems: 'center', justifyContent: 'center', marginTop: 16},
  segWrap: {position: 'absolute', width: 104, height: 104, alignItems: 'center'},
  seg: {width: 3, height: 9, borderRadius: 2},
  plate: {position: 'absolute', left: 10, top: 10, width: 84, height: 84, borderRadius: 42, borderWidth: 1,
    alignItems: 'center', justifyContent: 'center'},
  state: {marginTop: 8, fontSize: 13, fontWeight: '800'},
  cancel: {marginTop: 12, width: '100%', paddingVertical: 10, borderRadius: 14, borderWidth: 1, alignItems: 'center'},
  cancelText: {fontSize: 13, fontWeight: '800'},
});
