// QrGlassModal.tsx —— C4 统一玻璃扫码浮层：夸克 Cookie / 夸克 TV / 微信绑定 共用同一套
import React from 'react';
import {Modal, View, Text, Image, Pressable, StyleSheet} from 'react-native';
import {BlurView} from '@react-native-community/blur';
import {useTheme} from './ThemeContext';
import {Btn} from './components';

export default function QrGlassModal({visible, title, uri, tip, error, busy, onClose, onRetry, children}: {
  visible: boolean; title: string; uri?: string; tip?: string; error?: string; busy?: boolean;
  onClose: () => void; onRetry?: () => void; children?: React.ReactNode;
}) {
  const {theme: t} = useTheme();
  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      <View style={s.mask}>
        <BlurView style={StyleSheet.absoluteFill} blurType={t.dark ? 'dark' : 'light'} blurAmount={16}
          reducedTransparencyFallbackColor="rgba(10,20,32,.5)" />
        <Pressable style={StyleSheet.absoluteFill} onPress={onClose} />
        <View style={[s.card, {borderColor: t.glassBorder, backgroundColor: t.dark ? 'rgba(16,32,46,.90)' : 'rgba(255,255,255,.90)'}]}>
          <View pointerEvents="none" style={s.hi} />
          <Text style={[s.title, {color: t.text}]}>{title}</Text>
          <View style={s.qrWrap}>
            {uri ? <Image source={{uri}} style={s.qr} resizeMode="contain" />
              : <Text style={{color: t.muted, fontSize: 13}}>{busy ? '正在获取二维码…' : ''}</Text>}
          </View>
          {tip ? <Text style={[s.tip, {color: t.muted}]}>{tip}</Text> : null}
          {error ? <Text style={[s.err, {color: t.danger}]}>{error}</Text> : null}
          {children}
          <View style={s.btnRow}>
            {error && onRetry ? <Btn title="重试" kind="primary" onPress={onRetry} /> : null}
            <Btn title="关闭" kind="glass" onPress={onClose} />
          </View>
        </View>
      </View>
    </Modal>
  );
}

const s = StyleSheet.create({
  mask: {flex: 1, alignItems: 'center', justifyContent: 'center', padding: 22},
  card: {width: 310, maxWidth: '94%', borderRadius: 30, borderWidth: 1, paddingHorizontal: 20, paddingTop: 22, paddingBottom: 18,
    alignItems: 'center', overflow: 'hidden', shadowColor: '#0A1A30', shadowOpacity: 0.28, shadowRadius: 30, shadowOffset: {width: 0, height: 14}},
  hi: {position: 'absolute', top: 0, left: 16, right: 16, height: 1, backgroundColor: 'rgba(255,255,255,.95)'},
  title: {fontSize: 17, fontWeight: '800', marginBottom: 12},
  qrWrap: {width: 210, height: 210, borderRadius: 16, backgroundColor: '#FFFFFF', alignItems: 'center', justifyContent: 'center', overflow: 'hidden'},
  qr: {width: 210, height: 210, borderRadius: 16, backgroundColor: '#FFFFFF'},
  tip: {fontSize: 12, textAlign: 'center', marginTop: 10, lineHeight: 18},
  err: {fontSize: 12, textAlign: 'center', marginTop: 8},
  btnRow: {flexDirection: 'row', gap: 8, marginTop: 10, alignItems: 'center'},
});
