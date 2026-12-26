import React, {useEffect, useState} from 'react';
import {View, Text, TouchableOpacity, StyleSheet, ActivityIndicator, Platform} from 'react-native';
import {api, ApiError} from '../api';
import {useTheme} from '../ThemeContext';
import {tick} from '../haptics';
import {BrandGlyph} from '../brand';
import {Btn, Field, CompactSheet} from '../components';
import {useLocalService} from '../hooks/useLocalService';

type Mode = 'loading' | 'needBase' | 'setup' | 'login';

export default function AuthScreen({onDone}: {onDone: () => void}) {
  const {theme: t} = useTheme();
  const [base, setBase] = useState('');
  const [mode, setMode] = useState<Mode>('loading');
  const [user, setUser] = useState('');
  const [pass, setPass] = useState('');
  const [pass2, setPass2] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const [showServer, setShowServer] = useState(false);
  // 忘记密码时免密重置管理员账号（仅本机内置后端）
  const [resetOpen, setResetOpen] = useState(false);
  const [resetUser, setResetUser] = useState('');
  const [resetPass, setResetPass] = useState('');
  const [resetPass2, setResetPass2] = useState('');
  const [resetBusy, setResetBusy] = useState(false);
  const local = useLocalService();

  const probe = () => {
    setErr('');
    if (!api.base) { setMode('needBase'); return; }
    setMode('loading');
    api.get('/api/auth/state').then((s: any) => {
      setMode(s.initialized ? 'login' : 'setup');
      if (s.username) setUser(s.username);
    }).catch((e: any) => {
      setErr(e instanceof ApiError ? e.message : String(e));
      setShowServer(true);
      setMode('login');
    });
  };

  useEffect(() => {
    api.load().then(() => { setBase(api.base); probe(); });
  }, []);

  const saveBase = async () => {
    setErr('');
    if (!/^https?:\/\//.test(base.trim())) { setErr('地址需以 http:// 或 https:// 开头'); return; }
    await api.setBase(base.trim());
    setShowServer(false);
    probe();
  };

  const submit = async () => {
    setErr('');
    if (!user.trim() || !pass) { setErr('用户名和密码不能为空'); return; }
    if (pass.length < 6) { setErr('密码至少 6 位'); return; }
    if (mode === 'setup' && pass !== pass2) {
      setErr('两次密码不一致'); return;
    }
    setBusy(true);
    try {
      if (mode === 'setup') {
        await api.post('/api/auth/setup', {username: user.trim(), password: pass});
      } else {
        await api.post('/api/auth/login', {username: user.trim(), password: pass});
      }
      api.setSessionCred(user.trim(), pass); // 仅内存暂存，供 WebDAV 一键推送爆米花使用，不落盘
      onDone();
    } catch (e: any) {
      setErr(e instanceof ApiError ? e.message : String(e));
    } finally { setBusy(false); }
  };

  const doResetAdmin = async () => {
    setErr('');
    if (!resetUser.trim()) { setErr('请输入新用户名'); return; }
    if (resetPass.length < 6) { setErr('密码至少 6 位'); return; }
    if (resetPass !== resetPass2) { setErr('两次密码不一致'); return; }
    setResetBusy(true);
    try {
      await api.authForceReset(resetUser.trim(), resetPass);
      api.setSessionCred(resetUser.trim(), resetPass);
      setResetOpen(false);
      setResetUser(''); setResetPass(''); setResetPass2('');
      onDone();
    } catch (e: any) {
      setErr(e instanceof ApiError ? e.message : String(e));
    } finally { setResetBusy(false); }
  };

  if (mode === 'loading') {
    return <View style={[s.wrap, {backgroundColor: t.bg, justifyContent: 'center'}]}>
      <ActivityIndicator color={t.accent} size="large" />
    </View>;
  }

  const title = mode === 'needBase' ? '连接服务器'
    : mode === 'setup' ? '首次使用 · 注册管理员' : '登录';

  return (
    <View style={[s.wrap, {backgroundColor: t.bg}]}>
      <View style={s.inner}>
        <BrandGlyph size={56} />
        <Text style={[s.brand, {color: t.accent}]}>CLOUDSAVER</Text>
        <Text style={[s.sub, {color: t.muted}]}>{title}</Text>

        {mode === 'needBase' ? (
          <View style={{marginBottom: 14, borderRadius: 20, padding: 16, backgroundColor: t.panel}}>
            <Text style={[s.hint, {color: t.muted}]}>
              填写后端地址连接已有服务器。
            </Text>
            <Field label="后端地址" value={base} onChange={setBase} placeholder="https://your-server.com" />
            {err ? <Text style={{color: t.danger, fontSize: 12, lineHeight: 18, marginBottom: 10}}>{err}</Text> : null}
            <Btn title="连接" kind="primary" onPress={saveBase} />
            {Platform.OS === 'android' ? (<>
            <View style={s.sep} />
            <Text style={[s.hint, {color: t.muted}]}>没有外部服务器？在本机运行：</Text>
            <Field label="内网地址" value={local.address} onChange={local.setAddress} placeholder="http://127.0.0.1:8790" />
            <Text style={[s.state, {color: local.status === 'running' ? t.accent : t.muted}]}>
              状态：{local.status === 'running' ? '运行中' : '未运行'}
            </Text>
            <View style={s.btnRow}>
              <Btn title="▶ 运行" loading={local.busy} onPress={async () => {
                const b = await local.start();
                if (b) {
                  setBase(b);
                  await api.setBase(b);
                  await new Promise(r => setTimeout(r, 500));
                  probe();
                } else { setErr(local.error || '启动失败'); }
              }} />
              <Btn title="⏹ 停止" loading={local.busy} onPress={async () => { await local.stop(); }} />
            </View>
            </>) : null}
          </View>
        ) : (
          <View style={{marginBottom: 14, borderRadius: 20, padding: 16, backgroundColor: t.panel}}>
            <Field label="用户名" value={user} onChange={setUser} placeholder="用户名" />
            <Field label="密码" value={pass} onChange={setPass} placeholder="至少 6 位" secure />
            {mode === 'setup' ? (
              <Field label="确认密码" value={pass2} onChange={setPass2} secure />
            ) : null}
            {err ? <Text style={{color: t.danger, fontSize: 12, lineHeight: 18, marginBottom: 10}}>{err}</Text> : null}
            <Btn
              title={mode === 'setup' ? '注册并登录' : '登录'}
              kind="primary" onPress={submit} loading={busy}
            />
            {api.isLocalBackend() && mode === 'login' ? (
              <Btn title="忘记密码？重置管理员账号" kind="danger" onPress={() => setResetOpen(true)} />
            ) : null}
          </View>
        )}

        {mode !== 'needBase' ? (
          <View>
            <TouchableOpacity onPressIn={() => tick(8)} onPress={() => setShowServer(v => !v)} style={s.toggle}>
              <Text style={[s.toggleText, {color: t.muted}]}>服务器地址：{api.base}</Text>
            </TouchableOpacity>
            {showServer ? <View style={{marginBottom: 14, borderRadius: 20, padding: 16, backgroundColor: t.panel}}>
              <Field label="后端地址" value={base} onChange={setBase} placeholder="https://your-server.com" />
              <Btn title="保存地址" onPress={saveBase} />
            </View> : null}
          </View>
        ) : null}
      </View>
      <CompactSheet visible={resetOpen} title="重置管理员账号" onClose={() => setResetOpen(false)}>
        <Text style={[s.hint, {color: t.muted, marginBottom: 10}]}>
          仅本机后端可用。将清空当前账号并用下面的新账号替换；旧会话全部失效，夸克 Cookie、追更等配置不受影响。
        </Text>
        <Field label="新用户名" value={resetUser} onChange={setResetUser} placeholder="用户名" />
        <Field label="新密码（至少 6 位）" value={resetPass} onChange={setResetPass} secure />
        <Field label="确认新密码" value={resetPass2} onChange={setResetPass2} secure />
        {err ? <Text style={{color: t.danger, fontSize: 12, lineHeight: 18, marginBottom: 10}}>{err}</Text> : null}
        <Btn title={resetBusy ? '处理中…' : '确认重置'} kind="danger" loading={resetBusy} onPress={doResetAdmin} />
      </CompactSheet>
    </View>
  );
}

const s = StyleSheet.create({
  wrap: {flex: 1},
  inner: {padding: 20, paddingTop: 80},
  brand: {fontSize: 30, fontWeight: '800', letterSpacing: 3},
  sub: {fontSize: 14, marginBottom: 24, marginTop: 4},
  hint: {fontSize: 13, lineHeight: 20, marginBottom: 12},
  link: {fontSize: 13, marginTop: 14, textAlign: 'center'},
  toggle: {paddingVertical: 12},
  toggleText: {fontSize: 12},
  sep: {height: 1, backgroundColor: '#8884', marginVertical: 14},
  state: {fontSize: 12, marginVertical: 8},
  btnRow: {gap: 28, flexDirection: 'row', marginTop: 20, marginBottom: 20},
});
