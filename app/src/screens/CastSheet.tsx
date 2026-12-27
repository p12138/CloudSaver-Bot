// CastSheet.tsx —— F22 投屏入口与设备发现骨架（仅发现与状态，不推送播放流）
import React, {useCallback, useEffect, useState} from 'react';
import {
  ActivityIndicator, Modal, Pressable, ScrollView, StyleSheet, Text, View,
} from 'react-native';
import {CastNative} from '../native/CastNative';
import {
  castFailurePhase, castStatusText, CastDevice, CastPhase, dedupeDevices,
} from '../player/castLogic';

interface Props {
  visible: boolean;
  videoPath: string;
  onClose: () => void;
  onConnected: (device: CastDevice | null) => void;
}

const STATUS_COLOR: Partial<Record<CastPhase, string>> = {
  found: '#4fd39a',
  connected: '#4fd39a',
  empty: '#ffd06b',
  timeout: '#ffd06b',
  permission: '#ff7b7b',
};

export default function CastSheet({visible, videoPath, onClose, onConnected}: Props) {
  const [phase, setPhase] = useState<CastPhase>('idle');
  const [devices, setDevices] = useState<CastDevice[]>([]);
  const [connected, setConnected] = useState<CastDevice | null>(null);
  const [busyId, setBusyId] = useState('');
  const [err, setErr] = useState('');

  const scan = useCallback(async () => {
    setPhase('scanning');
    setErr('');
    setDevices([]);
    try {
      const rows = dedupeDevices(await CastNative.discover(2500));
      setDevices(rows);
      setPhase(rows.length ? 'found' : 'empty');
    } catch (e: any) {
      setErr(e?.message || String(e));
      setPhase(castFailurePhase(e));
    }
  }, []);

  useEffect(() => {
    if (!visible) return;
    CastNative.current().then(st => {
      if (st?.connected && st.device) {
        setConnected(st.device);
        setPhase('connected');
      } else {
        setConnected(null);
        scan();
      }
    }).catch(() => scan());
  }, [visible, scan]);

  const toggle = async (d: CastDevice) => {
    if (connected?.id === d.id) {
      await CastNative.disconnect().catch(() => {});
      setConnected(null);
      onConnected(null);
      setPhase(devices.length ? 'found' : 'empty');
      return;
    }
    setBusyId(d.id);
    setErr('');
    try {
      const ok = await CastNative.connect(d);
      if (!ok) throw new Error('当前平台不支持原生投屏发现');
      setConnected(d);
      onConnected(d);
      setPhase('connected');
    } catch (e: any) {
      setErr(e?.message || String(e));
    } finally {
      setBusyId('');
    }
  };

  return (
    <Modal transparent visible={visible} animationType="fade" onRequestClose={onClose}>
      <View style={s.mask}>
        <View style={s.box}>
          <Text style={s.title}>F22 投屏 · 设备发现</Text>
          <Text style={s.sub} numberOfLines={1}>{videoPath}</Text>
          <View style={s.statusRow}>
            <Text style={s.statusLbl}>发现状态</Text>
            <Text style={[s.statusVal, STATUS_COLOR[phase] ? {color: STATUS_COLOR[phase]} : null]}>
              {castStatusText(phase, devices.length)}
            </Text>
          </View>
          {phase === 'scanning' ? (
            <ActivityIndicator color="#ff9447" style={{marginVertical: 18}} />
          ) : (
            <ScrollView style={s.list}>
              {devices.map(d => {
                const isConn = connected?.id === d.id;
                return (
                  <Pressable key={d.id} style={[s.item, isConn ? s.itemOn : null]}
                    onPress={() => toggle(d)} disabled={!!busyId}>
                    <View style={{flex: 1, paddingRight: 8}}>
                      <Text style={s.itemTitle} numberOfLines={1}>{d.name}</Text>
                      <Text style={s.itemMeta} numberOfLines={1}>{d.meta}</Text>
                    </View>
                    <Text style={[s.itemAct, isConn ? s.itemActOn : null]}>
                      {busyId === d.id ? '连接中' : (isConn ? '已连接 · 断开' : '连接')}
                    </Text>
                  </Pressable>
                );
              })}
              {!devices.length && !!err && <Text style={s.msg}>{err}</Text>}
              {!devices.length && phase === 'empty' && !err && (
                <Text style={s.msg}>同一局域网未发现 DLNA 接收端；可检查路由器组播/AP 隔离后重试。</Text>
              )}
              {!devices.length && phase === 'permission' && (
                <Text style={s.msg}>需 Wi-Fi 与组播权限才能发现设备（AndroidManifest 已声明，无需运行时弹窗）。</Text>
              )}
            </ScrollView>
          )}
          {!!err && !!devices.length && <Text style={s.msg}>{err}</Text>}
          <Text style={s.note}>
            本阶段仅展示发现到的设备与连接状态；点「连接」不会推送视频流，接收端鉴权与直链推送待后续确认。
          </Text>
          <View style={s.btns}>
            <Pressable style={s.btn} onPress={scan} disabled={phase === 'scanning'}>
              <Text style={s.btnTxt}>重新扫描</Text>
            </Pressable>
            <Pressable style={[s.btn, s.btnPrimary]} onPress={onClose}>
              <Text style={s.btnPrimaryTxt}>关闭</Text>
            </Pressable>
          </View>
        </View>
      </View>
    </Modal>
  );
}

const s = StyleSheet.create({
  mask: {flex: 1, backgroundColor: 'rgba(0,0,0,0.72)', alignItems: 'center', justifyContent: 'center', padding: 22},
  box: {width: '100%', maxWidth: 440, backgroundColor: 'rgba(17,25,38,0.97)',
    borderWidth: 1, borderColor: 'rgba(255,255,255,0.12)', borderRadius: 18, padding: 16},
  title: {fontSize: 15, fontWeight: '800', color: '#eef2f8'},
  sub: {fontSize: 11, color: '#8e9aab', marginTop: 3, marginBottom: 10},
  statusRow: {flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8},
  statusLbl: {fontSize: 11, color: '#8e9aab'},
  statusVal: {fontSize: 11, color: '#ffb37a', fontWeight: '700'},
  list: {maxHeight: 230},
  item: {flexDirection: 'row', alignItems: 'center', backgroundColor: 'rgba(255,255,255,0.05)',
    borderWidth: 1, borderColor: 'rgba(255,255,255,0.09)', borderRadius: 10,
    paddingHorizontal: 10, paddingVertical: 9, marginBottom: 6},
  itemOn: {borderColor: 'rgba(255,148,71,0.55)', backgroundColor: 'rgba(255,148,71,0.10)'},
  itemTitle: {fontSize: 12, fontWeight: '700', color: '#eef2f8'},
  itemMeta: {fontSize: 10, color: '#8e9aab', marginTop: 2},
  itemAct: {fontSize: 11, color: '#ff9d3d', fontWeight: '700'},
  itemActOn: {color: '#4fd39a'},
  msg: {fontSize: 11, color: '#ffd06b', marginVertical: 8},
  note: {fontSize: 10, color: '#8e9aab', lineHeight: 15, marginTop: 8},
  btns: {flexDirection: 'row', gap: 8, marginTop: 10},
  btn: {flex: 1, alignItems: 'center', paddingVertical: 9, borderRadius: 10,
    backgroundColor: 'rgba(255,255,255,0.06)', borderWidth: 1, borderColor: 'rgba(255,255,255,0.10)'},
  btnPrimary: {backgroundColor: 'rgba(255,148,71,0.18)', borderColor: 'rgba(255,148,71,0.5)'},
  btnTxt: {color: '#eef2f8', fontSize: 12, fontWeight: '700'},
  btnPrimaryTxt: {color: '#ffb37a', fontSize: 12, fontWeight: '700'},
});
