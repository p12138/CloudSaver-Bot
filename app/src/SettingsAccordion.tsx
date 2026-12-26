// SettingsAccordion.tsx —— 设置 Tab 三行原地向下展开（完整设置 / 微信绑定 / 本机服务）
import React, {useEffect, useRef, useState} from 'react';
import {View, Text, Pressable, StyleSheet} from 'react-native';
import {useTheme} from './ThemeContext';
import {tick} from './haptics';
import {Btn, Field, Row, Toggle, CompactSheet} from './components';
import QrGlassModal from './QrGlassModal';
import {glassLensStyle} from './GlassBottomBar';
import {useHaptics} from './HapticsContext';
import {api} from './api';
import {PythonService} from './native/PythonService';

interface Account { bot_id: string; note?: string; }

export default function SettingsAccordion({onNavigate, onToast}: {
  onNavigate: (route: string) => void; onToast: (msg: string, tone?: 'info' | 'ok' | 'err') => void;
}) {
  const {theme: t} = useTheme();
  const {enabled: hapticOn, setEnabled: setHapticOn} = useHaptics();
  // 三行各自独立开关，默认第一行展开（与 HTML 确认版一致）
  const [open, setOpen] = useState<boolean[]>([true, false, false]);

  const [base, setBase] = useState(api.base);
  const [token, setToken] = useState(api.token);
  const [editConn, setEditConn] = useState(false);
  const [connBusy, setConnBusy] = useState(false);
  const [srcInfo, setSrcInfo] = useState('读取中…');

  const [accounts, setAccounts] = useState<Account[]>([]);
  const [qrOpen, setQrOpen] = useState(false);
  const [qrUri, setQrUri] = useState('');
  const [qrTip, setQrTip] = useState('用微信扫码，3 分钟内有效');
  const timer = useRef<any>(null);

  const [localStatus, setLocalStatus] = useState('查询中…');

  const loadAccounts = () => api.get('/api/accounts').then((d: any) => setAccounts(d.accounts || d || [])).catch(() => {});

  useEffect(() => {
    api.get('/api/settings/search').then((d: any) => {
      setSrcInfo(`内置搜索${d.builtin_enabled !== false ? '开启' : '关闭'} · PanSou ${d.pansou?.base_url || d.pansou_base_url ? '已配置' : '未配置'}`);
    }).catch(() => setSrcInfo('读取失败'));
    PythonService.status().then((s: string) => {
      const st = (s || '').split('|')[0];
      setLocalStatus(st === 'running' ? '本机后端运行中（:8790）' : '本机后端未运行');
    }).catch(() => setLocalStatus('状态未知'));
    loadAccounts();
    return () => { if (timer.current) clearInterval(timer.current); };
  }, []);

  const toggleRow = (i: number) => {
    tick(8);
    setOpen(prev => prev.map((v, j) => (j === i ? !v : v)));
    if (i === 1 && !open[1]) loadAccounts();
  };

  const stopBind = async () => {
    try { await api.post('/api/bind/cancel'); } catch (_) {}
    if (timer.current) clearInterval(timer.current);
    setQrOpen(false);
  };

  const startWxBind = async () => {
    try {
      const d = await api.post('/api/bind/start');
      setQrUri(api.mediaUrl('/qr/current.png'));
      setQrTip(d.status === 'waiting' ? '等待扫码…' : '正在启动扫码…');
      setQrOpen(true);
      if (timer.current) clearInterval(timer.current);
      timer.current = setInterval(async () => {
        try {
          const st = await api.get('/api/bind/status');
          if (st.status === 'confirmed') {
            clearInterval(timer.current);
            setQrOpen(false);
            onToast('微信绑定成功', 'ok');
            loadAccounts();
          } else if (st.status === 'idle') {
            clearInterval(timer.current);
            setQrOpen(false);
          }
        } catch (_) {}
      }, 1500);
    } catch (e: any) { onToast(e.message || String(e), 'err'); }
  };

  const rows = [
    {title: '完整设置', sub: '震动 / 连接 / 搜索源 / 媒体源 / 账号'},
    {title: '微信绑定', sub: '账号解绑 / 扫码绑定'},
    {title: '本机服务', sub: '运行状态 / 进入本机服务管理'},
  ];

  return (
    <View>
      {rows.map((r, i) => (
        <View key={r.title} style={[s.accItem, glassLensStyle(t.dark)]}>
          <Pressable onPress={() => toggleRow(i)} style={s.accHead} accessibilityRole="button" accessibilityState={{expanded: open[i]}}>
            <View style={{flex: 1}}>
              <Text style={[s.accTitle, {color: open[i] ? '#E86A0C' : t.text}]}>{r.title}</Text>
              <Text style={[s.accSub, {color: t.muted}]}>{r.sub}</Text>
            </View>
            <Text style={[s.accArrow, {color: open[i] ? '#E86A0C' : t.muted, transform: [{rotate: open[i] ? '90deg' : '0deg'}]}]}>›</Text>
          </Pressable>

          {open[i] ? (
            <View style={[s.accBody, {borderTopColor: t.glassBorder}]}>
              {i === 0 ? (
                <View>
                  <Toggle label="震动反馈（04 果冻开关）" value={hapticOn} onChange={setHapticOn} />
                  <Row label="后端地址" value={base || '未设置'} />
                  <Row label="搜索源" value={srcInfo} />
                  <View style={s.btnRow}>
                    <Btn title="编辑连接" kind="glass" onPress={() => { setBase(api.base); setToken(api.token); setEditConn(true); }} />
                    <Btn title="检测连接" kind="glass" loading={connBusy} onPress={async () => {
                      if (connBusy) return;
                      setConnBusy(true);
                      try { const d = await api.checkConnections(); onToast(d.all_ok ? '全部连接正常' : '部分连接不可用', d.all_ok ? 'ok' : 'err'); }
                      catch (e: any) { onToast(e.message || String(e), 'err'); }
                      finally { setConnBusy(false); }
                    }} />
                    <Btn title="模型配置" onPress={() => onNavigate('Model')} />
                  </View>
                  <Btn title="进入完整设置页 →" kind="primary" onPress={() => onNavigate('SettingsDetail')} />
                </View>
              ) : i === 1 ? (
                <View>
                  <Row label="已绑定账号" value={`${accounts.length} 个`} />
                  {accounts.map(a => (
                    <View key={a.bot_id} style={s.accRow}>
                      <Text style={{color: t.text, fontSize: 13, fontWeight: '600', flex: 1}} numberOfLines={1}>🤖 {a.bot_id}</Text>
                      <Btn title="解绑" kind="danger" onPress={() => api.post('/api/unbind', {bot_id: a.bot_id}).then(() => { onToast('已解绑', 'ok'); loadAccounts(); }).catch((e: any) => onToast(e.message || String(e), 'err'))} />
                    </View>
                  ))}
                  <View style={s.btnRow}>
                    <Btn title="开始绑定（扫码）" kind="primary" onPress={startWxBind} />
                    <Btn title="进入微信绑定 →" kind="glass" onPress={() => onNavigate('Wechat')} />
                  </View>
                </View>
              ) : (
                <View>
                  <Row label="运行状态" value={localStatus} />
                  <Row label="说明" value="停止/启动与 WebDAV 请到本机服务页操作" />
                  <View style={s.btnRow}>
                    <Btn title="进入本机服务 →" kind="primary" onPress={() => onNavigate('Local')} />
                  </View>
                </View>
              )}
            </View>
          ) : null}
        </View>
      ))}

      <CompactSheet visible={editConn} title="编辑连接" onClose={() => setEditConn(false)}>
        <Field label="后端地址" value={base} onChange={setBase} placeholder="https://your-server.com" />
        <Field label="访问令牌（可选）" value={token} onChange={setToken} placeholder="留空则用账号登录" secure />
        <Btn title="保存连接" kind="primary" onPress={async () => {
          try {
            if (!/^https?:\/\//.test(base)) throw new Error('地址需以 http(s):// 开头');
            await api.setBase(base); await api.setToken(token);
            setEditConn(false); onToast('连接设置已保存', 'ok');
          } catch (e: any) { onToast(String(e), 'err'); }
        }} />
      </CompactSheet>

      <QrGlassModal visible={qrOpen} title="微信扫码绑定" uri={qrUri} tip={qrTip} onClose={stopBind} />
    </View>
  );
}

const s = StyleSheet.create({
  accItem: {marginBottom: 10, overflow: 'hidden'},
  accHead: {flexDirection: 'row', alignItems: 'center', paddingHorizontal: 15, paddingVertical: 14},
  accTitle: {fontSize: 14, fontWeight: '800'},
  accSub: {fontSize: 11, marginTop: 3},
  accArrow: {fontSize: 22, fontWeight: '600', marginLeft: 8},
  accBody: {borderTopWidth: 1, paddingHorizontal: 14, paddingTop: 8, paddingBottom: 14},
  btnRow: {flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginVertical: 10},
  accRow: {flexDirection: 'row', alignItems: 'center', gap: 8, paddingVertical: 4},
});
