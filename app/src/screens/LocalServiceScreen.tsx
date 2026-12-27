import React, {useRef} from 'react';
import {useNavigation} from '@react-navigation/native';
import {View, Text, StyleSheet, Platform, Linking, Clipboard, Modal, TouchableOpacity, Image} from 'react-native';
import {useTheme} from '../ThemeContext';
import {api} from '../api';
import {Screen, Btn, Field, PanelHead, SectionTitle, ToastBridge, Row, Toggle} from '../components';
import QrGlassModal from '../QrGlassModal';
import GlassBottomBar, {glassLensStyle} from '../GlassBottomBar';
import {useLocalService} from '../hooks/useLocalService';
import {BootSetting} from '../native/BootSetting';

/** 本机服务：把手机当服务器，独立成一个主导航页 */
export default function LocalServiceScreen() {
  const {theme: t} = useTheme();
  const navigation = useNavigation();
  const local = useLocalService();
  const [msg, setMsg] = React.useState('');
  const [tone, setTone] = React.useState<'info' | 'ok' | 'err'>('info');
  const [wdStatus, setWdStatus] = React.useState<any>(null);
  const [wdPort, setWdPort] = React.useState('5246');
  const [wdHost, setWdHost] = React.useState('');
  const [wdBusy, setWdBusy] = React.useState(false);
  const [bootEnabled, setBootEnabled] = React.useState(false);
  const [bgAllowed, setBgAllowed] = React.useState<number>(-1); // -1 未知 / 0 未放行 / 1 已放行
  // 302 转码加速（卡顿视频用）+ 夸克TV 扫码授权
  const [tc302, setTc302] = React.useState(false);
  const [tvAuthorized, setTvAuthorized] = React.useState(false);
  const [tvLastError, setTvLastError] = React.useState('');
  const [qrOpen, setQrOpen] = React.useState(false);
  const [qrUri, setQrUri] = React.useState('');
  const [qrMsg, setQrMsg] = React.useState('');
  const [qrBusy, setQrBusy] = React.useState(false);
  const [qrError, setQrError] = React.useState('');
  const qrTimer = useRef<any>(null);
  const qrGen = useRef(0);

  const flash = (m: string, tone_: 'info' | 'ok' | 'err' = 'ok') => { setMsg(m); setTone(tone_); };

  // WebDAV 状态与一键推送
  const loadWd = () => { api.webdavStatus().then((d: any) => {
    setWdStatus(d); setWdPort(String(d.port || 5246)); setWdHost(d.host || '');
    setTc302(!!d.transcode_302); setTvAuthorized(!!d.tv_authorized); setTvLastError(d.tv_last_error || '');
  }).catch(() => {}); };
  React.useEffect(() => { loadWd(); }, []);
  React.useEffect(() => {
    BootSetting.isEnabled().then(setBootEnabled).catch(() => {});
    BootSetting.isBackgroundAllowed().then(setBgAllowed).catch(() => {});
  }, []);
  React.useEffect(() => () => { if (qrTimer.current) clearInterval(qrTimer.current); }, []);

  const wdBmh = async () => {
    const st = wdStatus || {};
    const host = wdHost.trim() || (st.detected_hosts || [])[0] || '';
    if (!host) { flash('没有检测到局域网地址，请在上方手动填写', 'err'); return; }
    const port = Number(wdPort) || 5246;
    let cred: any;
    try { cred = await api.webdavCred(); }
    catch (e: any) { flash('获取 WebDAV 凭据失败：' + (e.message || String(e)), 'err'); return; }
    // 爆米花智能粘贴识别引擎只认英文 key 的 key:value 格式（scheme/host/port/username/password/path），
    // 中文标签+全角冒号+标题行它解析不了（这是"我的能识别、朋友不行"的真根因）。
    // 密码优先用登录时内存暂存的明文密码（稳定不过期），取不到才回退会话 token。
    const saved = api.getSessionCred();
    const pwd = (saved && saved.p) || cred.token;
    const user = (saved && saved.u) || cred.username;
    const cfgText = 'scheme:HTTP host:' + host + ' port:' + port + '\n'
      + 'username:' + user + ' password:' + pwd + ' path:/dav';
    try { Clipboard.setString(cfgText); } catch (_) {}
    flash('已复制爆米花可识别配置：打开爆米花 → 资源库 → 添加资源 → WebDAV → 智能粘贴 → 粘贴并识别', 'ok');
    Linking.openURL('filmly://launch').catch(() => flash('已复制配置，请手动打开网易爆米花', 'info'));
  };
  const closeQr = () => {
    qrGen.current++;
    if (qrTimer.current) { clearInterval(qrTimer.current); qrTimer.current = null; }
    setQrOpen(false); setQrBusy(false);
  };
  const startTvQr = async (autoEnable: boolean) => {
    const gen = ++qrGen.current;
    setQrMsg(''); setQrUri(''); setQrError(''); setQrBusy(true); setQrOpen(true);
    try {
      const d: any = await api.quarkTvLoginStart();
      if (gen !== qrGen.current) return;
      if (!d?.qr_png) throw new Error(d?.message || '二维码生成失败');
      setQrUri('data:' + (d.qr_mime || 'image/jpeg') + ';base64,' + d.qr_png);
      setQrMsg('用夸克 App 扫码授权，3 分钟内有效');
      if (qrTimer.current) clearInterval(qrTimer.current);
      qrTimer.current = setInterval(async () => {
        try {
          const s: any = await api.quarkTvLoginStatus();
          if (gen !== qrGen.current) return;
          if (s?.ok && s.status === 'waiting') return;
          if (s?.ok && s.status === 'confirmed') {
            closeQr();
            setTvAuthorized(true);
            if (autoEnable) {
              try { const st: any = await api.webdavTranscode(true); setTc302(!!st.transcode_302); setTvLastError(st.tv_last_error || ''); } catch (_) {}
            }
            flash(autoEnable ? '夸克TV 授权成功，已开启 302 转码' : '夸克TV 授权成功', 'ok');
            return;
          }
          closeQr();
          const em = s?.message || (
            s?.status === 'expired' ? '二维码已过期，请重新扫码' :
            s?.status === 'canceled' ? '已取消授权，请重新扫码' : '授权失败，请重试');
          flash(em, 'err');
        } catch (e: any) {
          if (gen !== qrGen.current) return;
          closeQr(); flash(e.message || String(e), 'err');
        }
      }, 3000);
    } catch (e: any) {
      if (gen !== qrGen.current) return;
      setQrBusy(false);
      setQrError(e.message || String(e));
    }
  };
  const running = local.status === 'running';

  return (
    <View style={{flex: 1}}>
    <Screen bottomPad={112}>
      <PanelHead eyebrow="Local Engine" title="本机服务"
        desc="把手机变成服务器，局域网内其他设备也能访问。" />

      <Btn title="▶ 自研播放器 · F06 跳过片头片尾（实验）" kind="glass" onPress={() => (navigation as any).push?.('Player')} />

      <View style={s.statRow}>
        <View style={s.statCell}>
<View><Text style={{fontSize: 11, color: t.muted}}>服务状态 · 内置后端</Text><Text style={{fontSize: 24, fontWeight: '800', color: running ? t.ok : t.gold, marginTop: 4}}>{running ? '运行中' : '未运行'}</Text></View>
        </View>
        <View style={s.statCell}>
          <View><Text style={{fontSize: 11, color: t.muted}}>监听地址 · 回环端口</Text><Text style={{fontSize: 24, fontWeight: '800', color: t.text, marginTop: 4}}>:8790</Text></View>
        </View>
      </View>

      {Platform.OS === 'android' ? (
        <>
          <SectionTitle>运行控制</SectionTitle>
          <View style={[glassLensStyle(t.dark), {marginBottom: 14, padding: 16}]}>
            <Field label="内网地址" value={local.address} onChange={local.setAddress} placeholder="http://127.0.0.1:8790" />
            <View style={s.stateRow}>
              <View style={[s.dot, {backgroundColor: running ? t.ok : t.gold}]} />
              <Text style={[s.state, {color: running ? t.ok : t.muted}]}>
                {running ? '运行中' : local.status === 'error' ? '出错' : '未运行'}
                {local.error ? ' · ' + local.error : ''}
              </Text>
            </View>
          </View>
        </>
      ) : (
        <Text style={{color: t.muted, fontSize: 13, lineHeight: 20, paddingVertical: 12}}>提示：本机后端服务仅在 Android 可用；iOS 请连接外部服务器。</Text>
      )}
      <SectionTitle>夸克网盘 WebDAV · 网易爆米花挂载</SectionTitle>
      <View style={[glassLensStyle(t.dark), {marginBottom: 14, padding: 16}]}>
        <Text style={[s.hintCenter, {color: t.muted}]}>
          账号密码自动用当前登录态，不另填。填端口点「运行」，再点「一键推送」即可在爆米花直接观看。
        </Text>
        <Row label="状态" value={wdStatus && wdStatus.running ? '运行中' : '未运行'} />
        <Row label="访问地址" value={(wdHost || (wdStatus && (wdStatus.detected_hosts || [])[0]) || '自动检测') + ':' + (wdPort || '5246') + '/dav'} />
        <Field label="转发端口" value={wdPort} onChange={setWdPort} placeholder="5246" />
        <Field label="局域网地址（可改，留空自动检测）" value={wdHost} onChange={setWdHost} placeholder={(wdStatus && (wdStatus.detected_hosts || [])[0]) || '留空自动检测'} />
        <View style={s.btnRow}>
          <Btn title={wdBusy ? '处理中…' : '运行 WebDAV'} kind="primary" loading={wdBusy} onPress={async () => {
            if (wdBusy) return; setWdBusy(true);
            try { setWdStatus(await api.webdavStart(Number(wdPort) || 5246, wdHost.trim())); flash('WebDAV 已运行', 'ok'); }
            catch (e: any) { flash(e.message || String(e), 'err'); }
            finally { setWdBusy(false); }
          }} />
          <Btn title="停止" kind="glass" onPress={async () => {
            try { setWdStatus(await api.webdavStop()); flash('WebDAV 已停止'); }
            catch (e: any) { flash(e.message || String(e), 'err'); }
          }} />
          <Btn title="刷新状态" kind="glass" onPress={loadWd} />
        </View>
        <View style={s.btnRow}>
          <Btn title="一键推送到网易爆米花" kind="primary" onPress={wdBmh} />
        </View>
        <Toggle label="302 转码加速（卡顿视频用）" value={tc302} onChange={async (v) => {
          if (v && !tvAuthorized) { startTvQr(true); return; }
          setTc302(v);
          try {
            const st: any = await api.webdavTranscode(v);
            setTc302(!!st.transcode_302);
            setTvLastError(st.tv_last_error || '');
            flash(v ? '已开启 302 转码加速（转码流）' : '已关闭 302，走原画质并发分片', 'ok');
          } catch (e: any) { setTc302(!v); flash(e.message || String(e), 'err'); }
        }} />
        <Text style={[s.hintCenter, {color: t.muted}]}>
          卡顿视频打开：302 直连夸克转码流（约 4Mbps，更流畅但画质略降）；不卡就关闭：原画质并发分片。
        </Text>
        <Row label="夸克TV授权" value={tvAuthorized ? '已授权' : '未授权'} />
        {tvLastError ? (
          <Text style={[s.hintCenter, {color: t.danger}]}>302 上次失败原因：{tvLastError}</Text>
        ) : null}
        <View style={s.btnRow}>
          <Btn title="夸克TV 扫码授权" kind="glass" onPress={() => startTvQr(false)} />
        </View>
      </View>

      {Platform.OS === 'android' ? (
        <>
          <SectionTitle>开机自启 · 常驻保活</SectionTitle>
          <View style={[glassLensStyle(t.dark), {marginBottom: 14, padding: 16}]}>
            <Text style={[s.hintCenter, {color: t.muted}]}>
              开启后，手机重启会自动拉起本机后端(:8790)与 WebDAV(:5246)。
              小米/红米还需点下方按钮，在 MIUI「自启动管理」里放行 CloudSaver，开机广播才能送达。
            </Text>
            <Toggle label="开机自启本机服务与 WebDAV" value={bootEnabled} onChange={async (v) => {
              setBootEnabled(v);
              try { await BootSetting.setEnabled(v); flash(v ? '开机自启已开启' : '开机自启已关闭', 'ok'); }
              catch (e: any) { flash(e.message || String(e), 'err'); }
            }} />
            <Row label="后台运行权限" value={bgAllowed === 1 ? '已放行' : bgAllowed === 0 ? '未放行 · 需手动开启' : '未知 · 请手动确认'} />
            <View style={s.btnRow}>
              <Btn title="MIUI 自启动管理" kind="primary" onPress={async () => {
                try { const ok = await BootSetting.openAutoStartSettings(); if (!ok) flash('未找到设置页，请到 设置→应用管理→自启动 手动开启', 'info'); }
                catch (e: any) { flash(e.message || String(e), 'err'); }
              }} />
              <Btn title="应用详情页" kind="glass" onPress={async () => {
                try { await BootSetting.openAppDetails(); } catch (e: any) { flash(e.message || String(e), 'err'); }
              }} />
            </View>
          </View>
        </>
      ) : null}

      <QrGlassModal visible={qrOpen} title="夸克TV 扫码授权" uri={qrUri}
        tip={qrMsg || (qrBusy ? '正在获取二维码…' : '')} error={qrError} busy={qrBusy}
        onClose={closeQr} onRetry={() => startTvQr(false)} />
      <ToastBridge text={msg} tone={tone} />
    </Screen>
    <GlassBottomBar>
      <Btn compact title="▶ 运行" kind="primary" loading={local.busy} onPress={async () => {
        const b = await local.start();
        if (b) { await api.setBase(b); setMsg(`服务已运行：${b}`); setTone('ok'); }
        else { setMsg(local.error || '启动失败'); setTone('err'); }
      }} />
      <Btn compact title="⏹ 停止" loading={local.busy} onPress={async () => { await local.stop(); setMsg('本机服务已停止'); setTone('info'); }} />
      <Btn compact title="刷新状态" kind="glass" onPress={loadWd} />
    </GlassBottomBar>
    </View>
  );
}

const s = StyleSheet.create({
  statRow: {flexDirection: 'row'}, statCell: {flex: 1, marginRight: 8},
  stateRow: {flexDirection: 'row', alignItems: 'center', marginVertical: 10},
  dot: {width: 9, height: 9, borderRadius: 5, marginRight: 8},
  state: {fontSize: 13, fontWeight: '600'},
  btnRow: {gap: 28, flexDirection: 'row', flexWrap: 'wrap', marginTop: 20, marginBottom: 20},
  hintCenter: {fontSize: 11, textAlign: 'center', marginTop: 10},
  qrMask: {position: 'absolute', top: 0, left: 0, right: 0, bottom: 0},
  qrBox: {position: 'absolute', left: 30, right: 30, top: '32%', borderRadius: 18, borderWidth: 1,
    padding: 20, alignItems: 'center'},
  qrTitle: {fontSize: 16, fontWeight: '700', marginBottom: 14},
  qrImg: {width: 220, height: 220, backgroundColor: '#fff', borderRadius: 12, marginBottom: 12},
  qrTip: {fontSize: 12, textAlign: 'center', marginBottom: 14},
  qrErr: {fontSize: 12, textAlign: 'center'},
  qrBtnRow: {flexDirection: 'row', gap: 28, marginTop: 16},
});
