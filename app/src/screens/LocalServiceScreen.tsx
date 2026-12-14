import React from 'react';
import {View, Text, StyleSheet, Platform} from 'react-native';
import {useTheme} from '../ThemeContext';
import {api} from '../api';
import {Screen, Card, Btn, Field, Notice, PanelHead, SectionTitle, StatCard, ToastBridge} from '../components';
import {useLocalService} from '../hooks/useLocalService';

/** 本机服务：把手机当服务器，独立成一个主导航页 */
export default function LocalServiceScreen() {
  const {theme: t} = useTheme();
  const local = useLocalService();
  const [msg, setMsg] = React.useState('');
  const [tone, setTone] = React.useState<'info' | 'ok' | 'err'>('info');
  const running = local.status === 'running';

  return (
    <Screen title="本机服务">
      <PanelHead eyebrow="Local Engine" title="本机服务"
        desc="把手机变成服务器，局域网内其他设备也能访问。" />

      <View style={s.statRow}>
        <View style={s.statCell}>
          <StatCard label="服务状态" sub="内置后端" value={running ? '●' : '○'}
            tone={running ? 'ok' : 'gold'} />
        </View>
        <View style={s.statCell}>
          <StatCard label="监听地址" sub="回环端口" value=":8790" tone="accent" />
        </View>
      </View>

      {Platform.OS === 'android' ? (
        <>
          <SectionTitle>运行控制</SectionTitle>
          <Card glow>
            <Field label="内网地址" value={local.address} onChange={local.setAddress} placeholder="http://127.0.0.1:8790" />
            <View style={s.stateRow}>
              <View style={[s.dot, {backgroundColor: running ? t.ok : t.gold}]} />
              <Text style={[s.state, {color: running ? t.ok : t.muted}]}>
                {running ? '运行中' : local.status === 'error' ? '出错' : '未运行'}
                {local.error ? ' · ' + local.error : ''}
              </Text>
            </View>
            <View style={s.btnRow}>
              <Btn title="▶ 运行" kind="primary" loading={local.busy} onPress={async () => {
                const b = await local.start();
                if (b) {
                  await api.setBase(b);
                  setMsg(`服务已运行：${b}`); setTone('ok');
                } else { setMsg(local.error || '启动失败'); setTone('err'); }
              }} />
              <Btn title="⏹ 停止" loading={local.busy} onPress={async () => {
                await local.stop(); setMsg('本机服务已停止'); setTone('info');
              }} />
            </View>
          </Card>
        </>
      ) : (
        <Notice text="本机后端服务仅在 Android 可用；iOS 请连接外部服务器。" />
      )}
      <ToastBridge text={msg} tone={tone} />
    </Screen>
  );
}

const s = StyleSheet.create({
  statRow: {flexDirection: 'row'}, statCell: {flex: 1, marginRight: 8},
  stateRow: {flexDirection: 'row', alignItems: 'center', marginVertical: 10},
  dot: {width: 9, height: 9, borderRadius: 5, marginRight: 8},
  state: {fontSize: 13, fontWeight: '600'},
  btnRow: {flexDirection: 'row', flexWrap: 'wrap'},
});
