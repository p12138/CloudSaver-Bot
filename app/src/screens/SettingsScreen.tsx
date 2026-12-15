import React, {useEffect, useState} from 'react';
import {View, Text, StyleSheet, Platform} from 'react-native';
import {useNavigation} from '@react-navigation/native';
import {api} from '../api';
import {useTheme} from '../ThemeContext';
import {useAuth} from '../AuthContext';
import {BrandSwitcher, BRAND_ICONS, useBrand} from '../brand';
import {THEME_ORDER, THEME_LABELS, ThemeChoice} from '../theme';
import {Screen, Card, Btn, Field, Row, PanelHead, SectionTitle, OptionCard, ToastBridge, CompactSheet, Segmented} from '../components';
import {useGlass, GlassSlider} from '../glass';

export default function SettingsScreen({embedded = false}: {embedded?: boolean}) {
  const {theme: t, name: themeName, setTheme} = useTheme();
  const {blur, mode, setMode} = useGlass();
  const {icon} = useBrand();
  const navigation = useNavigation();
  const {signOut} = useAuth();
  const [base, setBase] = useState(api.base);
  const [token, setToken] = useState(api.token);
  const [pansou, setPansou] = useState('');
  const [timeout, setTimeout_] = useState('20');
  const [msg, setMsg] = useState('');
  const [tone, setTone] = useState<'info' | 'ok' | 'err'>('info');
  const [sheet, setSheet] = useState<'conn' | 'search' | null>(null);

  useEffect(() => {
    api.get('/api/settings/search').then((d: any) => {
      setPansou(d.pansou?.base_url || d.pansou_base_url || '');
      setTimeout_(String(d.pansou?.timeout ?? d.pansou_timeout ?? 20));
    }).catch(() => {});
  }, []);

  const flash = (m: string, tone_: 'info' | 'ok' | 'err' = 'ok') => { setMsg(m); setTone(tone_); };

  return (
    <Screen title="设置" embedded={embedded}>
      <PanelHead eyebrow="Settings" title="设置"
        desc="品牌图标、主题、连接与网盘凭证，都在这里。" />

      <SectionTitle>应用图标 · 内置 4 套可切换</SectionTitle>
      <Card glow>
        <BrandSwitcher />
        <Text style={[s.hintCenter, {color: t.muted}]}>当前：{BRAND_ICONS[icon].name} · {BRAND_ICONS[icon].sub}</Text>
        <Text style={[s.hintCenter, {color: t.muted}]}>{Platform.OS === 'android' ? '点按即切换手机桌面图标，部分桌面需稍等或重启桌面生效' : 'iOS 不支持更换桌面图标，此处仅切换应用内徽标'}</Text>
      </Card>

      <SectionTitle>主题 · 浅色 / 深色 / 跟随系统</SectionTitle>
      <View style={s.themeRow}>
        {THEME_ORDER.map(n => {
          const active = n === themeName;
          return (
            <OptionCard key={n}
              title={THEME_LABELS[n]}
              icon={n === 'day' ? '☀' : n === 'night' ? '☾' : '◐'}
              badge={active ? '使用中' : '选择'}
              selected={active} flex
              onPress={() => { setTheme(n as ThemeChoice); flash(`已切换到「${THEME_LABELS[n]}」`); }}
            />
          );
        })}
      </View>

      <SectionTitle>玻璃质感 · 导航毛玻璃强度</SectionTitle>
      <Card>
        <Segmented items={[{key: 'blur', label: '仅模糊'}, {key: 'glass', label: '玻璃质感'}]}
          value={mode} onChange={k => setMode(k as 'blur' | 'glass')} />
        <GlassSlider />
        <Text style={[s.hintCenter, {color: t.muted}]}>
          {mode === 'glass' ? '玻璃质感：模糊 + 玻璃叠层' : '仅模糊：只调模糊强度'}
          {' · '}当前 {blur}/25（越大越毛，越小越透明）
        </Text>
      </Card>

      <SectionTitle>连接</SectionTitle>
      <Card>
        <Row label="后端地址" value={base || '未设置'} />
        <Row label="访问令牌" value={token ? '••••••' : '未设置'} />
        <View style={s.btnRow}>
          <Btn title="编辑连接" kind="glass" onPress={() => setSheet('conn')} />
        </View>
      </Card>

      <SectionTitle>搜索源</SectionTitle>
      <Card>
        <Row label="PanSou" value={pansou || '默认'} />
        <Row label="超时" value={`${timeout} 秒`} />
        <View style={s.btnRow}>
          <Btn title="编辑搜索源" kind="glass" onPress={() => setSheet('search')} />
        </View>
      </Card>

      <SectionTitle>管理</SectionTitle>
      <Card>
        <View style={s.btnRow}>
          <Btn title="模型配置" kind="glass" onPress={() => (navigation as any).navigate('Model')} />
          <Btn title="退出登录" kind="danger" onPress={() => signOut()} />
        </View>
      </Card>

      <CompactSheet visible={sheet === 'conn'} title="编辑连接" onClose={() => setSheet(null)}>
        <Field label="后端地址" value={base} onChange={setBase} placeholder="https://your-server.com" />
        <Field label="访问令牌（可选，脚本直连用）" value={token} onChange={setToken} placeholder="留空则用账号登录" secure />
        <Btn title="保存连接" kind="primary" onPress={async () => {
          try {
            if (!/^https?:\/\//.test(base)) throw new Error('地址需以 http(s):// 开头');
            await api.setBase(base); await api.setToken(token);
            setSheet(null); flash('连接设置已保存');
          } catch (e: any) { flash(String(e), 'err'); }
        }} />
      </CompactSheet>
      <CompactSheet visible={sheet === 'search'} title="编辑搜索源" onClose={() => setSheet(null)}>
        <Field label="PanSou 地址" value={pansou} onChange={setPansou} placeholder="https://so.252035.xyz" />
        <Field label="超时（秒）" value={timeout} onChange={setTimeout_} placeholder="20" />
        <Btn title="保存" kind="primary" onPress={async () => {
          try {
            await api.post('/api/settings/search', {
              sources: ['pansou'],
              pansou_base_url: pansou.trim(), pansou_timeout: Number(timeout) || 20,
            });
            setSheet(null); flash('搜索源已保存');
          } catch (e: any) { flash(e.message || String(e), 'err'); }
        }} />
      </CompactSheet>
      <ToastBridge text={msg} tone={tone} />
      <Row label="版本" value={Platform.OS === 'ios' ? 'CloudSaver 0.3.22 (iOS)' : 'CloudSaver 0.3.22 (原生 · 内置服务)'} />
    </Screen>
  );
}

const s = StyleSheet.create({
  themeRow: {flexDirection: 'row'},
  btnRow: {flexDirection: 'row', flexWrap: 'wrap', marginTop: 6},
  hintCenter: {fontSize: 11, textAlign: 'center', marginTop: 10},
});
