// DriveSettingsSheet.tsx —— 网盘 Tab 内的 Cookie / 根目录 / 扫码设置弹层（取消网盘二级页后内嵌于此）
import React, {useEffect, useRef, useState} from 'react';
import {View, Text} from 'react-native';
import {api} from './api';
import {Btn, Field, CompactSheet} from './components';
import QrGlassModal from './QrGlassModal';

export default function DriveSettingsSheet({visible, onClose, currentRoot, onRootSaved}: {
  visible: boolean; onClose: () => void; currentRoot: string;
  onRootSaved: (root: string) => void;
}) {
  const [rootInput, setRootInput] = useState(currentRoot);
  const [rootBusy, setRootBusy] = useState(false);
  const [cookie, setCookie] = useState('');
  const [cookieMsg, setCookieMsg] = useState('');
  const [cookieBusy, setCookieBusy] = useState(false);
  const [qrOpen, setQrOpen] = useState(false);
  const [qrUri, setQrUri] = useState('');
  const [qrMsg, setQrMsg] = useState('');
  const [qrError, setQrError] = useState('');
  const [qrBusy, setQrBusy] = useState(false);
  const timer = useRef<any>(null);
  const genRef = useRef(0);

  useEffect(() => { setRootInput(currentRoot); }, [currentRoot, visible]);
  useEffect(() => () => { if (timer.current) clearInterval(timer.current); }, []);

  const closeQr = () => {
    genRef.current++;
    if (timer.current) { clearInterval(timer.current); timer.current = null; }
    setQrOpen(false); setQrBusy(false);
  };

  const startQr = async () => {
    const gen = ++genRef.current;
    setQrMsg(''); setQrUri(''); setQrError(''); setQrBusy(true); setQrOpen(true);
    try {
      const d: any = await api.post('/api/quark/login/start');
      if (gen !== genRef.current) return;
      if (!d?.qr_png) throw new Error(d?.message || '二维码生成失败');
      setQrUri('data:image/png;base64,' + d.qr_png);
      setQrMsg('用夸克 App 扫码，3 分钟内有效');
      if (timer.current) clearInterval(timer.current);
      timer.current = setInterval(async () => {
        try {
          const s: any = await api.get('/api/quark/login/status');
          if (gen !== genRef.current) return;
          if (s?.ok && s.status === 'waiting') return;
          closeQr();
          setCookieMsg(s?.ok && s.status === 'confirmed' ? '扫码登录成功，Cookie 已保存' : (s?.message || '扫码未完成'));
        } catch (e: any) {
          if (gen !== genRef.current) return;
          closeQr(); setCookieMsg(e.message || String(e));
        }
      }, 3000);
    } catch (e: any) {
      if (gen !== genRef.current) return;
      setQrBusy(false);
      setQrError(e.message || String(e));
    }
  };

  return (
    <View>
      <CompactSheet visible={visible} title="网盘设置（Cookie / 根目录）" onClose={onClose}>
        <Field label="夸克 Cookie（留空不修改）" value={cookie} onChange={setCookie} placeholder="粘贴整段 Cookie" multiline />
        <View style={{flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 10}}>
          <Btn compact title="保存 Cookie" kind="primary" loading={cookieBusy} onPress={async () => {
            if (!cookie.trim()) { setCookieMsg('请先粘贴 Cookie'); return; }
            setCookieBusy(true);
            try {
              await api.post('/api/settings/search', {quark_cookie: cookie});
              setCookie(''); setCookieMsg('夸克 Cookie 已保存');
            } catch (e: any) { setCookieMsg(e.message || String(e)); }
            finally { setCookieBusy(false); }
          }} />
          <Btn compact title="扫码登录" kind="glass" onPress={startQr} />
          <Btn compact title="测试连接" kind="glass" onPress={async () => {
            try { const d: any = await api.post('/api/settings/quark/test'); setCookieMsg(d?.message || d?.status || '测试完成'); }
            catch (e: any) { setCookieMsg(e.message || String(e)); }
          }} />
        </View>
        {cookieMsg ? <Text style={{fontSize: 12, marginBottom: 8}}>{cookieMsg}</Text> : null}

        <Field label="网盘根目录" value={rootInput} onChange={setRootInput} placeholder="/来自：分享/影视" />
        <Btn compact title="保存并进入该目录" kind="primary" loading={rootBusy} onPress={async () => {
          const p = rootInput.trim();
          if (!p) return;
          setRootBusy(true);
          try {
            const d: any = await api.post('/api/settings/drive-root', {path: p});
            onRootSaved(d.root || p);
            onClose();
          } catch (e: any) { setCookieMsg(e.message || String(e)); }
          finally { setRootBusy(false); }
        }} />
      </CompactSheet>

      <QrGlassModal visible={qrOpen} title="夸克扫码登录" uri={qrUri}
        tip={qrMsg || (qrBusy ? '正在获取二维码…' : '')} error={qrError} busy={qrBusy}
        onClose={closeQr} onRetry={startQr} />
    </View>
  );
}
