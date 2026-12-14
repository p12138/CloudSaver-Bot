import React, {useEffect, useState} from 'react';
import {View, Text, StyleSheet, Platform} from 'react-native';
import {useNavigation} from '@react-navigation/native';
import {api} from '../api';
import {useTheme} from '../ThemeContext';
import {useAuth} from '../AuthContext';
import {BrandSwitcher, BRAND_ICONS, useBrand} from '../brand';
import {THEME_ORDER, THEME_LABELS, ThemeChoice} from '../theme';
import {Screen, Card, Btn, Field, Notice, Row, PanelHead, SectionTitle, OptionCard} from '../components';

export default function SettingsScreen({embedded = false}: {embedded?: boolean}) {
  const {theme: t, name: themeName, setTheme} = useTheme();
  const {icon} = useBrand();
  const navigation = useNavigation();
  const {signOut} = useAuth();
  const [base, setBase] = useState(api.base);
  const [token, setToken] = useState(api.token);
  const [pansou, setPansou] = useState('');
  const [timeout, setTimeout_] = useState('20');
  const [quarkCookie, setQuarkCookie] = useState('');
  const [quarkMasked, setQuarkMasked] = useState('未设置');
  const [quarkLen, setQuarkLen] = useState(0);
  const [quarkBusy, setQuarkBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [tone, setTone] = useState<'info' | 'ok' | 'err'>('info');

  useEffect(() => {
    api.get('/api/settings/search').then((d: any) => {
      setPansou(d.pansou?.base_url || d.pansou_base_url || '');
      setTimeout_(String(d.pansou?.timeout ?? d.pansou_timeout ?? 20));
      setQuarkMasked(d.quark?.cookie || '未设置');
      setQuarkLen(Number(d.quark?.length || 0));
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
              selected={active}
              onPress={() => { setTheme(n as ThemeChoice); flash(`已切换到「${THEME_LABELS[n]}」`); }}
            />
          );
        })}
      </View>

      <SectionTitle>连接</SectionTitle>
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

      <SectionTitle>搜索源</SectionTitle>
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

      <SectionTitle>夸克网盘 Cookie</SectionTitle>
      <Card glow>
        <View style={s.cookieHead}>
          <Text style={[s.cookieDot, {backgroundColor: quarkLen > 0 ? t.ok : t.gold}]} />
          <Text style={[s.cookieStatus, {color: t.textDim}]}>
            {quarkLen > 0 ? `已配置（长度 ${quarkLen}，${quarkMasked}）` : '未配置 Cookie'}
          </Text>
        </View>
        <Text style={[s.hint, {color: t.muted}]}>
          从浏览器 pan.quark.cn 复制整段 Cookie 粘贴到下方；留空保存表示不修改。
        </Text>
        <Field label="Cookie（整段粘贴）"
          value={quarkCookie} onChange={setQuarkCookie}
          placeholder={quarkMasked} multiline />
        <View style={s.btnRow}>
          <Btn title="保存 Cookie" kind="primary" loading={quarkBusy} onPress={async () => {
            try {
              setQuarkBusy(true);
              const d: any = await api.post('/api/settings/search', {quark_cookie: quarkCookie});
              setQuarkCookie('');
              setQuarkMasked(d?.quark?.cookie || '未设置');
              setQuarkLen(Number(d?.quark?.length || 0));
              flash('夸克 Cookie 已保存');
            } catch (e: any) { flash(e.message || String(e), 'err'); }
            finally { setQuarkBusy(false); }
          }} />
          <Btn title="测试连接" kind="glass" onPress={async () => {
            try {
              const d: any = await api.post('/api/settings/quark/test');
              flash(d?.message || d?.status || '测试完成', d?.ok === false ? 'err' : 'ok');
            } catch (e: any) { flash(e.message || String(e), 'err'); }
          }} />
        </View>
      </Card>

      <SectionTitle>管理</SectionTitle>
      <Card>
        <View style={s.btnRow}>
          <Btn title="模型配置" kind="glass" onPress={() => (navigation as any).navigate('Model')} />
          <Btn title="退出登录" kind="danger" onPress={() => signOut()} />
        </View>
      </Card>

      {msg ? <Notice text={msg} tone={tone} /> : null}
      <Row label="版本" value={Platform.OS === 'ios' ? 'CloudSaver 0.3.6 (iOS)' : 'CloudSaver 0.3.6 (原生 · 内置服务)'} />
    </Screen>
  );
}

const s = StyleSheet.create({
  themeRow: {flexDirection: 'row'},
  btnRow: {flexDirection: 'row', flexWrap: 'wrap', marginTop: 6},
  hint: {fontSize: 12, lineHeight: 18, marginBottom: 8},
  hintCenter: {fontSize: 11, textAlign: 'center', marginTop: 10},
  cookieHead: {flexDirection: 'row', alignItems: 'center', marginBottom: 6},
  cookieDot: {width: 9, height: 9, borderRadius: 5, marginRight: 8},
  cookieStatus: {fontSize: 13, fontWeight: '600'},
});
