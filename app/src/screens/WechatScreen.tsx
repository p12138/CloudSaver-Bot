import React, {useEffect, useRef, useState} from 'react';
import {View, Text, StyleSheet, Image} from 'react-native';
import {api} from '../api';
import {useTheme} from '../ThemeContext';
import {Screen, Card, Btn, Field, Row, PanelHead, SectionTitle, ToastBridge, EmptyState} from '../components';

interface Account { bot_id: string; note?: string; }

export default function WechatScreen({embedded = false}: {embedded?: boolean}) {
  const {theme: t} = useTheme();
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [status, setStatus] = useState('idle');
  const [qr, setQr] = useState('');
  const [code, setCode] = useState('');
  const [msg, setMsg] = useState('');
  const timer = useRef<any>(null);

  const loadAccounts = () => api.get('/api/accounts').then((d: any) => setAccounts(d.accounts || d || []))
    .catch(() => {});
  useEffect(() => { loadAccounts(); return () => { if (timer.current) clearInterval(timer.current); }; }, []);

  const poll = () => {
    if (timer.current) clearInterval(timer.current);
    timer.current = setInterval(async () => {
      try {
        const d = await api.get('/api/bind/status');
        setStatus(d.status);
        if (d.status === 'confirmed' || d.status === 'idle') {
          clearInterval(timer.current);
          if (d.status === 'confirmed') { setMsg('绑定成功'); loadAccounts(); }
        }
      } catch (_) {}
    }, 1500);
  };

  const start = async () => {
    setMsg(''); setCode('');
    try {
      const d = await api.post('/api/bind/start');
      setStatus(d.status); setQr(api.mediaUrl('/qr/current.png')); poll();
    } catch (e: any) { setMsg(e.message || String(e)); }
  };

  const submitCode = async () => {
    try { await api.post('/api/bind/verifycode', {code: code.trim()}); setMsg('配对码已提交'); }
    catch (e: any) { setMsg(e.message || String(e)); }
  };

  const unbind = (id: string) => api.post('/api/unbind', {bot_id: id})
    .then(() => { setMsg('已解绑'); loadAccounts(); }).catch((e: any) => setMsg(e.message || String(e)));

  const statusText: Record<string, string> = {
    idle: '空闲', starting: '启动中', waiting: '等待扫码', need_verifycode: '需要配对码',
    confirmed: '已确认', error: '出错',
  };

  return (
    <Screen title="微信绑定" embedded={embedded}>
      <PanelHead eyebrow="WeChat Bridge" title="微信绑定"
        desc="绑定微信机器人，把分享链接和指令接进 CloudSaver。" />

      <SectionTitle>已绑定账号 · {accounts.length}</SectionTitle>
      <Card>
        {accounts.length === 0 ? <EmptyState icon="◉" title="暂无绑定账号" desc="点下方「开始绑定」扫码接入微信机器人。" compact /> : null}
        {accounts.map(a => (
          <View key={a.bot_id} style={s.acc}>
            <View style={s.accInfo}>
              <Text style={[s.accId, {color: t.text}]}>🤖 {a.bot_id}</Text>
              {a.note ? <Text style={{color: t.muted, fontSize: 12}}>{a.note}</Text> : null}
            </View>
            <Btn title="解绑" kind="danger" onPress={() => unbind(a.bot_id)} />
          </View>
        ))}
      </Card>

      <SectionTitle>扫码绑定新账号</SectionTitle>
      <Card glow>
        <Row label="状态" value={statusText[status] || status} />
        {qr && status !== 'idle' && status !== 'confirmed' ? (
          <Image source={{uri: qr}} style={s.qr} />
        ) : null}
        <View style={s.btnRow}>
          <Btn title="开始绑定" kind="primary" onPress={start} />
          <Btn title="取消" onPress={async () => { await api.post('/api/bind/cancel'); clearInterval(timer.current); setStatus('idle'); setQr(''); }} />
        </View>
        {status === 'need_verifycode' ? <View style={s.codeRow}>
          <Field label="配对码" value={code} onChange={setCode} placeholder="输入微信显示的配对码" />
          <Btn title="提交" kind="primary" onPress={submitCode} />
        </View> : null}
      </Card>

      <ToastBridge text={msg} />
    </Screen>
  );
}

const s = StyleSheet.create({
  acc: {flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingVertical: 8 },
  accInfo: {flex: 1}, accId: {fontSize: 13, fontWeight: '600'},
  qr: {width: 200, height: 200, alignSelf: 'center', backgroundColor: '#fff', marginVertical: 12, borderRadius: 10},
  btnRow: {gap: 28, flexDirection: 'row', marginTop: 20, marginBottom: 20},
  codeRow: {marginTop: 12},
});
