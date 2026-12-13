import React from 'react';
import {View, Text, StyleSheet, Platform} from 'react-native';
import {useTheme} from '../ThemeContext';
import {api} from '../api';
import {Screen, Card, Btn, Field, Notice} from '../components';
import {useLocalService} from '../hooks/useLocalService';

/** 本机服务：把手机当服务器，独立成一个主导航页 */
export default function LocalServiceScreen() {
  const {theme: t} = useTheme();
  const local = useLocalService();
  const [msg, setMsg] = React.useState('');
  const [tone, setTone] = React.useState<'info' | 'ok' | 'err'>('info');

  return (
    <Screen title="本机服务">
      {Platform.OS === 'android' ? (
        <Card>
          <Text style={[s.hint, {color: t.muted}]}>
            在本机直接运行 CloudSaver 后端；局域网内其他设备也可用该地址访问。
          </Text>
          <Field label="内网地址" value={local.address} onChange={local.setAddress} placeholder="http://127.0.0.1:8790" />
          <Text style={[s.state, {color: local.status === 'running' ? t.accent : t.muted}]}>
            状态：{local.status === 'running' ? '运行中' : local.status === 'error' ? '出错' : '未运行'}
            {local.error ? ' · ' + local.error : ''}
          </Text>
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
      ) : (
        <Notice text="本机后端服务仅在 Android 可用；iOS 请连接外部服务器。" />
      )}
      {msg ? <Notice text={msg} tone={tone} /> : null}
    </Screen>
  );
}

const s = StyleSheet.create({
  hint: {fontSize: 12, lineHeight: 18, marginBottom: 10},
  state: {fontSize: 12, marginVertical: 8},
  btnRow: {flexDirection: 'row', marginTop: 6},
});
