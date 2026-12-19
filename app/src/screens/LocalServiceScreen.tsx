import React from 'react';
import {View, Text, StyleSheet, Platform, Linking, Clipboard} from 'react-native';
import {useTheme} from '../ThemeContext';
import {api} from '../api';
import {Screen, Card, Btn, Field, Notice, PanelHead, SectionTitle, StatCard, ToastBridge, Row} from '../components';
import {useLocalService} from '../hooks/useLocalService';

/** 本机服务：把手机当服务器，独立成一个主导航页 */
export default function LocalServiceScreen() {
  const {theme: t} = useTheme();
  const local = useLocalService();
  const [msg, setMsg] = React.useState('');
  const [tone, setTone] = React.useState<'info' | 'ok' | 'err'>('info');
  const [wdStatus, setWdStatus] = React.useState<any>(null);
  const [wdPort, setWdPort] = React.useState('5246');
  const [wdHost, setWdHost] = React.useState('');
  const [wdBusy, setWdBusy] = React.useState(false);

  const flash = (m: string, tone_: 'info' | 'ok' | 'err' = 'ok') => { setMsg(m); setTone(tone_); };

  // WebDAV 状态与一键推送
  const loadWd = () => { api.webdavStatus().then((d: any) => {
    setWdStatus(d); setWdPort(String(d.port || 5246)); setWdHost(d.host || '');
  }).catch(() => {}); };
  React.useEffect(() => { loadWd(); }, []);

  const wdBmh = async () => {
    const st = wdStatus || {};
    const host = wdHost.trim() || (st.detected_hosts || [])[0] || '';
    if (!host) { flash('没有检测到局域网地址，请在上方手动填写', 'err'); return; }
    const port = Number(wdPort) || 5246;
    let cred: any;
    try { cred = await api.webdavCred(); }
    catch (e: any) { flash('获取 WebDAV 凭据失败：' + (e.message || String(e)), 'err'); return; }
    // 凭据由当前登录会话派生，账号密码自动带出，无需退出重登
    const cfg = 'scheme:HTTP host:' + host + ' port:' + port + ' username:' + cred.username + ' password:' + cred.token + ' path:/dav';
    try { Clipboard.setString(cfg); } catch (_) {}
    flash('已打开网易爆米花，配置已复制。请在「资源库 → + → WebDAV → 智能粘贴」点识别添加（账号密码已自动填入）', 'ok');
    Linking.openURL('filmly://launch').catch(() => flash('无法打开网易爆米花，请确认已安装', 'err'));
  };
  const running = local.status === 'running';

  return (
    <Screen>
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
      <SectionTitle>夸克网盘 WebDAV · 网易爆米花挂载</SectionTitle>
      <Card>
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
      </Card>

      <ToastBridge text={msg} tone={tone} />
    </Screen>
  );
}

const s = StyleSheet.create({
  statRow: {flexDirection: 'row'}, statCell: {flex: 1, marginRight: 8},
  stateRow: {flexDirection: 'row', alignItems: 'center', marginVertical: 10},
  dot: {width: 9, height: 9, borderRadius: 5, marginRight: 8},
  state: {fontSize: 13, fontWeight: '600'},
  btnRow: {gap: 28, flexDirection: 'row', flexWrap: 'wrap', marginTop: 20, marginBottom: 20},
  hintCenter: {fontSize: 11, textAlign: 'center', marginTop: 10},
});
