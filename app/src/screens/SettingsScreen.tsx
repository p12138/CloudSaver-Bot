import React, {useEffect, useState} from 'react';
import {View, Text, TouchableOpacity, StyleSheet, Platform} from 'react-native';
import {useNavigation} from '@react-navigation/native';
import {api} from '../api';
import {useTheme} from '../ThemeContext';
import {useAuth} from '../AuthContext';
import {THEME_ORDER, THEMES, THEME_LABELS, Theme, ThemeName, ThemeChoice} from '../theme';
import {Screen, Card, Btn, Field, Notice, Row} from '../components';

export default function SettingsScreen({embedded = false}: {embedded?: boolean}) {
  const {theme: t, name: themeName, setTheme} = useTheme();
  const navigation = useNavigation();
  const {signOut} = useAuth();
  const [base, setBase] = useState(api.base);
  const [token, setToken] = useState(api.token);
  const [pansou, setPansou] = useState('');
  const [timeout, setTimeout_] = useState('20');
  const [msg, setMsg] = useState('');
  const [tone, setTone] = useState<'info' | 'ok' | 'err'>('info');

  useEffect(() => {
    api.get('/api/settings/search').then((d: any) => {
      setPansou(d.pansou_base_url || '');
      setTimeout_(String(d.pansou_timeout ?? 20));
    }).catch(() => {});
  }, []);

  const flash = (m: string, tone_: 'info' | 'ok' | 'err' = 'ok') => { setMsg(m); setTone(tone_); };

  return (
    <Screen title="设置" embedded={embedded}>
      <Text style={[s.h, {color: t.textDim}]}>主题</Text>
      <Card>
        <View style={s.themes}>
          {THEME_ORDER.map(n => {
            const active = n === themeName;
            // 跟随系统没有固定色板，沿用当前生效主题的颜色示意
            const swatch: Theme = n === 'system' ? t : THEMES[n as ThemeName];
            return <TouchableOpacity key={n} onPress={() => { setTheme(n as ThemeChoice); flash(`已切换到「${THEME_LABELS[n]}」`); }}
              style={[s.themeChip, {borderColor: active ? t.accent : t.line, backgroundColor: active ? t.panel : 'transparent'}]}>
              <View style={[s.swatch, {backgroundColor: swatch.bg, borderColor: swatch.line}]}>
                <View style={[s.swatchAccent, {backgroundColor: swatch.accent}]} />
              </View>
              <Text style={[s.themeLabel, {color: active ? t.accent : t.textDim}]}>{THEME_LABELS[n]}</Text>
            </TouchableOpacity>;
          })}
        </View>
      </Card>

      <Text style={[s.h, {color: t.textDim}]}>连接</Text>
      <Card>
        <Field label="后端地址" value={base} onChange={setBase} placeholder="https://your-server.com" />
        <Field label="访问令牌（可选，脚本直连用）" value={token} onChange={setToken} placeholder="留空则用账号登录" secure />
        <View style={s.btnRow}>
          <Btn title="保存连接" kind="primary" onPress={async () => {
            try {
              if (!/^https?:\/\//.test(base)) throw new Error('地址需以 http(s):// 开头');
              await api.setBase(base); await api.setToken(token);
              flash('连接设置已保存');
            } catch (e: any) { flash(String(e), 'err'); }
          }} />
        </View>
      </Card>


      <Text style={[s.h, {color: t.textDim}]}>搜索源</Text>
      <Card>
        <Field label="PanSou 地址" value={pansou} onChange={setPansou} placeholder="https://so.252035.xyz" />
        <Field label="超时（秒）" value={timeout} onChange={setTimeout_} placeholder="20" />
        <View style={s.btnRow}>
          <Btn title="保存" kind="primary" onPress={async () => {
            try {
              await api.post('/api/settings/search', {
                pansou_base_url: pansou.trim(), pansou_timeout: Number(timeout) || 20,
              });
              flash('搜索源已保存');
            } catch (e: any) { flash(e.message || String(e), 'err'); }
          }} />
        </View>
      </Card>

      <Text style={[s.h, {color: t.textDim}]}>管理</Text>
      <Card>
        <View style={s.btnRow}>
          <Btn title="模型配置" onPress={() => (navigation as any).navigate('Model')} />
          <Btn title="退出登录" kind="danger" onPress={() => signOut()} />
        </View>
      </Card>

      {msg ? <Notice text={msg} tone={tone} /> : null}
      <Row label="版本" value={Platform.OS === 'ios' ? 'CloudSaver App 1.0 (iOS · 客户端)' : 'CloudSaver App 2.0 (原生 · 内置服务)'} />
    </Screen>
  );
}

const s = StyleSheet.create({
  h: {fontSize: 13, fontWeight: '700', marginVertical: 10, letterSpacing: 1},
  themes: {flexDirection: 'row', flexWrap: 'wrap'},
  themeChip: {width: '30%', margin: '1.5%', borderWidth: 1, borderRadius: 6, padding: 8, alignItems: 'center'},
  swatch: {width: 30, height: 22, borderRadius: 3, borderWidth: 1, justifyContent: 'center', alignItems: 'center', marginBottom: 6},
  swatchAccent: {width: 14, height: 4, borderRadius: 2},
  themeLabel: {fontSize: 12},
  btnRow: {flexDirection: 'row', marginTop: 6},
  hint: {fontSize: 12, lineHeight: 18, marginBottom: 8},
  state: {fontSize: 12, marginVertical: 8},
});
