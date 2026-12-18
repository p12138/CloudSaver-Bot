import React, {useEffect, useState} from 'react';
import {View, Text, StyleSheet, Platform, Linking} from 'react-native';
import {useNavigation} from '@react-navigation/native';
import {api} from '../api';
import {useTheme} from '../ThemeContext';
import {useAuth} from '../AuthContext';
import {BrandSwitcher, BRAND_ICONS, useBrand} from '../brand';
import {THEME_ORDER, THEME_LABELS, ThemeChoice} from '../theme';
import {Screen, Card, Btn, Field, Row, PanelHead, SectionTitle, OptionCard, ToastBridge, CompactSheet, Segmented, Toggle} from '../components';
import {useGlass, GlassSlider} from '../glass';
import {useHaptics} from '../HapticsContext';
import {checkUpdate, startDownload, queryDownload, installApk, UpdateInfo, DownloadProgress} from '../updater';

export default function SettingsScreen({embedded = false}: {embedded?: boolean}) {
  const {theme: t, name: themeName, setTheme} = useTheme();
  const {blur, mode, setMode} = useGlass();
  const {enabled: hapticOn, setEnabled: setHapticOn} = useHaptics();
  const {icon} = useBrand();
  const navigation = useNavigation();
  const {signOut} = useAuth();
  const [base, setBase] = useState(api.base);
  const [token, setToken] = useState(api.token);
  const [pansou, setPansou] = useState('');
  const [timeout, setTimeout_] = useState('20');
  const [msg, setMsg] = useState('');
  const [tone, setTone] = useState<'info' | 'ok' | 'err'>('info');
  const [sheet, setSheet] = useState<'conn' | 'search' | 'media' | null>(null);
  const [doubanUser, setDoubanUser] = useState('');
  const [doubanPass, setDoubanPass] = useState('');
  const [doubanCookie, setDoubanCookie] = useState('');
  const [tmdbKey, setTmdbKey] = useState('');
  const [mediaState, setMediaState] = useState({douban: '', tmdb: '', wish: ''});
  const [loginBusy, setLoginBusy] = useState(false);
  const [showCookie, setShowCookie] = useState(false);
  const [wishUsers, setWishUsers] = useState('');
  const [connItems, setConnItems] = useState<any[] | null>(null);
  const [connBusy, setConnBusy] = useState(false);
  const [extSources, setExtSources] = useState<Array<{name: string; url_template: string; enabled: boolean}>>([]);
  const [extName, setExtName] = useState('');
  const [extTpl, setExtTpl] = useState('');
  // 在线更新
  const [updInfo, setUpdInfo] = useState<UpdateInfo | null>(null);
  const [updBusy, setUpdBusy] = useState(false);
  const [updProg, setUpdProg] = useState<DownloadProgress | null>(null);
  const [updTimer, setUpdTimer] = useState<any>(null);
  // WebDAV（夸克网盘 → 网易爆米花）
  const [wdStatus, setWdStatus] = useState<any>(null);
  const [wdPort, setWdPort] = useState('5246');
  const [wdHost, setWdHost] = useState('');
  const [wdBusy, setWdBusy] = useState(false);

  useEffect(() => {
    api.get('/api/settings/search').then((d: any) => {
      setPansou(d.pansou?.base_url || d.pansou_base_url || '');
      setTimeout_(String(d.pansou?.timeout ?? d.pansou_timeout ?? 20));
      setExtSources((d.external_sources || []).map((x: any) => ({
        name: String(x.name || ''), url_template: String(x.url_template || ''), enabled: x.enabled !== false,
      })));
    }).catch(() => {});
    api.getMediaSettings().then((d: any) => {
      const us = d.douban_wish_users || [];
      setWishUsers(us.join(', '));
      setMediaState({
        douban: d.douban_configured ? '已配置' : '未配置',
        tmdb: d.tmdb_configured ? '已配置' : '未配置',
        wish: us.length ? `${us.length} 位用户` : '未配置',
      });
    }).catch(() => {});
  }, []);

  const flash = (m: string, tone_: 'info' | 'ok' | 'err' = 'ok') => { setMsg(m); setTone(tone_); };

  // WebDAV 状态与一键推送
  const loadWd = () => { api.webdavStatus().then((d: any) => {
    setWdStatus(d); setWdPort(String(d.port || 5246)); setWdHost(d.host || '');
  }).catch(() => {}); };
  useEffect(() => { loadWd(); }, []);

  const wdBmh = () => {
    const cred = api.getSessionCred();
    if (!cred || !cred.p) { flash('请先退出再重新登录一次（登录时需在内存暂存账号密码，才能一键生成配置）', 'err'); return; }
    const st = wdStatus || {};
    const host = wdHost.trim() || (st.detected_hosts || [])[0] || '';
    if (!host) { flash('没有检测到局域网地址，请在上方手动填写', 'err'); return; }
    const port = Number(wdPort) || 5246;
    const qs = 'import=webdav&name=CloudSaver&host=' + encodeURIComponent(host)
      + '&port=' + encodeURIComponent(String(port)) + '&scheme=http'
      + '&username=' + encodeURIComponent(cred.u) + '&password=' + encodeURIComponent(cred.p)
      + '&path=' + encodeURIComponent('/dav');
    Linking.openURL('https://bmh.163.com/la/?' + qs).catch(() => flash('无法打开网易爆米花，请确认已安装', 'err'));
  };

  // 在线更新：检查版本
  const doCheckUpdate = async () => {
    setUpdBusy(true); setUpdInfo(null); setUpdProg(null);
    try {
      const info = await checkUpdate();
      if (!info.hasUpdate) { flash(`已是最新版本 ${info.version}`); return; }
      setUpdInfo(info);
    } catch (e: any) { flash(e.message || String(e), 'err'); }
    finally { setUpdBusy(false); }
  };

  // 在线更新：下载并轮询，完成后调起安装器
  const doDownloadUpdate = async () => {
    if (!updInfo) return;
    setUpdBusy(true);
    try {
      const fileName = `CloudSaver-${updInfo.version}.apk`;
      const id = await startDownload(updInfo.apkUrl, fileName);
      flash('已开始下载，可在通知栏查看进度');
      if (updTimer) clearInterval(updTimer);
      const timer = setInterval(async () => {
        try {
          const p = await queryDownload(id);
          setUpdProg(p);
          if (p.state === 'done') {
            clearInterval(timer); setUpdTimer(null); setUpdBusy(false);
            await installApk(p.localPath || '');
            flash('下载完成，请在系统安装器确认安装');
          } else if (p.state === 'failed') {
            clearInterval(timer); setUpdTimer(null); setUpdBusy(false);
            flash(p.message || '下载失败', 'err');
          }
        } catch (e: any) {
          clearInterval(timer); setUpdTimer(null); setUpdBusy(false);
          flash(e.message || String(e), 'err');
        }
      }, 1500);
      setUpdTimer(timer);
    } catch (e: any) { setUpdBusy(false); flash(e.message || String(e), 'err'); }
  };

  return (
    <Screen title="设置" embedded={embedded}>
      <PanelHead eyebrow="Settings" title="设置"
        desc="品牌图标、主题、连接与网盘凭证，都在这里。" />

      <SectionTitle>应用图标 · 内置 4 套可切换</SectionTitle>
      <Card glow>
        <BrandSwitcher />
        <Text style={[s.hintCenter, {color: t.muted}]}>当前：{BRAND_ICONS[icon].name} · {BRAND_ICONS[icon].sub}</Text>
        <Text style={[s.hintCenter, {color: t.muted}]}>{Platform.OS === 'android' ? '点按立即预览应用内图标，桌面图标下次重启 App 后生效' : 'iOS 不支持更换桌面图标，此处仅切换应用内徽标'}</Text>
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

      <SectionTitle>震动反馈 · 全局开关</SectionTitle>
      <Card>
        <Toggle label="点按按钮 / 开关时轻震" value={hapticOn} onChange={setHapticOn} />
        <Text style={[s.hintCenter, {color: t.muted}]}>
          {hapticOn ? '已开启：顶部导航、子导航、悬浮菜单与所有开关按钮都有轻震反馈' : '已关闭：所有控件不再震动'}
        </Text>
      </Card>

      <SectionTitle>连接</SectionTitle>
      <Card>
        <Row label="后端地址" value={base || '未设置'} />
        <Row label="访问令牌" value={token ? '••••••' : '未设置'} />
        <View style={s.btnRow}>
          <Btn title="编辑连接" kind="glass" onPress={() => setSheet('conn')} />
          <Btn title={connBusy ? '检测中…' : '检测连接'} kind="glass" loading={connBusy} onPress={async () => {
            if (connBusy) return;
            setConnBusy(true); setConnItems(null);
            try {
              const d = await api.checkConnections();
              setConnItems(d.items || []);
              flash(d.all_ok ? '全部连接正常' : '部分连接不可用，详见下方检测结果', d.all_ok ? 'ok' : 'err');
            } catch (e: any) { flash(e.message || String(e), 'err'); }
            finally { setConnBusy(false); }
          }} />
        </View>
        {connItems ? connItems.map((it: any, i: number) => (
          <Row key={i} label={it.name} value={`${it.ok ? '正常' : '不可用'} · ${it.latency_ms}ms · ${it.message}`} />
        )) : null}
      </Card>

      <SectionTitle>搜索源</SectionTitle>
      <Card>
        <Row label="PanSou" value={pansou || '默认'} />
        <Row label="超时" value={`${timeout} 秒`} />
        <Row label="自定义站点" value={extSources.length ? `${extSources.length} 个（${extSources.filter(x => x.enabled).length} 启用）` : '未配置'} />
        <View style={s.btnRow}>
          <Btn title="编辑搜索源" kind="glass" onPress={() => setSheet('search')} />
        </View>
      </Card>

      <SectionTitle>媒体源 · 豆瓣 / TMDB（用于海报墙高清海报）</SectionTitle>
      <Card>
        <Row label="豆瓣账号" value={mediaState.douban} />
        <Row label="TMDB API Key" value={mediaState.tmdb} />
        <Row label="想看清单" value={mediaState.wish} />
        <View style={s.btnRow}>
          <Btn title="编辑媒体源" kind="glass" onPress={() => setSheet('media')} />
        </View>
      </Card>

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
        <Text style={[s.hintCenter, {color: t.muted, marginTop: 12}]}>
          自定义资源站 · URL 模板用 {'{keyword}'} 占位关键词，需返回 JSON
        </Text>
        {extSources.map((x, i) => (
          <View key={i} style={s.btnRow}>
            <View style={{flex: 1}}>
              <Row label={x.name || `站点${i + 1}`} value={x.enabled ? '启用' : '停用'} />
            </View>
            <Btn title={x.enabled ? '停用' : '启用'} kind="glass" onPress={() =>
              setExtSources(prev => prev.map((y, j) => j === i ? {...y, enabled: !y.enabled} : y))} />
            <Btn title="删除" kind="danger" onPress={() =>
              setExtSources(prev => prev.filter((_, j) => j !== i))} />
          </View>
        ))}
        <Field label="站点名称" value={extName} onChange={setExtName} placeholder="如：海搜" />
        <Field label="URL 模板" value={extTpl} onChange={setExtTpl} placeholder="https://site.com/api?q={keyword}" multiline />
        <Btn title="添加站点" kind="glass" onPress={() => {
          const n = extName.trim(), tpl = extTpl.trim();
          if (!n || !tpl || !tpl.includes('{keyword}')) { flash('站点名必填，URL 模板须含 {keyword}', 'err'); return; }
          setExtSources(prev => [...prev, {name: n, url_template: tpl, enabled: true}]);
          setExtName(''); setExtTpl(''); flash('已添加站点（记得点保存）', 'ok');
        }} />
        <Btn title="保存" kind="primary" onPress={async () => {
          try {
            await api.post('/api/settings/search', {
              sources: ['pansou'],
              pansou_base_url: pansou.trim(), pansou_timeout: Number(timeout) || 20,
              external_sources: extSources.filter(x => x.name.trim() && x.url_template.includes('{keyword}')),
            });
            setSheet(null); flash('搜索源已保存');
          } catch (e: any) { flash(e.message || String(e), 'err'); }
        }} />
      </CompactSheet>
      <CompactSheet visible={sheet === 'media'} title="媒体源设置" onClose={() => setSheet(null)}>
        <Text style={[s.hintCenter, {color: t.muted, marginBottom: 8}]}>
          豆瓣：账号密码登录；若触发验证码，自动改用浏览器登录后粘贴 Cookie。
        </Text>
        <Field label="豆瓣账号" value={doubanUser} onChange={setDoubanUser} placeholder="你的豆瓣手机号/邮箱" />
        <Field label="豆瓣密码" value={doubanPass} onChange={setDoubanPass} placeholder="登录密码" secure />
        <Btn title={loginBusy ? '登录中…' : '登录豆瓣'} kind="primary" loading={loginBusy}
          onPress={async () => {
            if (loginBusy) return;
            if (!doubanUser.trim() || !doubanPass.trim()) { flash('请填写豆瓣账号和密码', 'err'); return; }
            setLoginBusy(true);
            try {
              const r = await api.doubanLogin(doubanUser.trim(), doubanPass.trim());
              if (r.ok) { flash('豆瓣登录成功，Cookie 已保存', 'ok'); setShowCookie(false); setMediaState(p => ({...p, douban: '已配置'})); }
              else {
                setShowCookie(true);
                flash(r.need_captcha ? '需要验证码，请改用浏览器登录并粘贴 Cookie' : (r.message || '登录失败，请粘贴 Cookie'), 'err');
              }
            } catch (e: any) { setShowCookie(true); flash(e.message || String(e), 'err'); }
            finally { setLoginBusy(false); }
          }} />
        {showCookie ? (
          <Field label="豆瓣 Cookie（浏览器登录后从开发者工具复制，填 dbcl2=…）"
            value={doubanCookie} onChange={setDoubanCookie} placeholder="dbcl2=xxxxx; …" multiline />
        ) : null}
        <Field label="TMDB API Key（v3，设置→API）" value={tmdbKey} onChange={setTmdbKey} placeholder="32 位 API Key" />
        <Field label="豆瓣想看用户ID（纯数字，多个用逗号分隔，免登录）"
          value={wishUsers} onChange={setWishUsers} placeholder="如 1000001, 12345678" multiline />
        <Btn title="保存凭证" kind="primary" onPress={async () => {
          try {
            const body: any = {
              tmdb_api_key: tmdbKey.trim(),
              douban_wish_users: wishUsers.split(/[,，\s]+/).map(x => x.trim()).filter(x => /^\d+$/.test(x)),
            };
            if (showCookie && doubanCookie.trim()) body.douban_cookie = doubanCookie.trim();
            const d = await api.saveMediaSettings(body);
            const us = d.douban_wish_users || [];
            setWishUsers(us.join(', '));
            setMediaState({
              douban: d.douban_configured ? '已配置' : '未配置',
              tmdb: d.tmdb_configured ? '已配置' : '未配置',
              wish: us.length ? `${us.length} 位用户` : '未配置',
            });
            setSheet(null); flash('媒体源凭证已保存');
          } catch (e: any) { flash(e.message || String(e), 'err'); }
        }} />
      </CompactSheet>
      <ToastBridge text={msg} tone={tone} />
      <Row label="版本" value={Platform.OS === 'ios' ? 'CloudSaver 0.3.25 (iOS)' : 'CloudSaver 0.3.25 (原生 · 内置服务)'} />
      {Platform.OS === 'android' ? <Btn title={updBusy ? '检查中…' : '检查更新'} kind="glass" loading={updBusy} onPress={doCheckUpdate} /> : null}
      <CompactSheet visible={!!updInfo} title="发现新版本" onClose={() => setUpdInfo(null)}>
        {updInfo ? <View>
          <Text style={{color: t.text, fontSize: 15, fontWeight: '700', marginBottom: 8}}>CloudSaver {updInfo.version}</Text>
          <Text style={{color: t.muted, fontSize: 12, lineHeight: 18, marginBottom: 10}} numberOfLines={6}>{updInfo.notes}</Text>
          {updProg ? <Text style={{color: t.muted, fontSize: 12, marginBottom: 8}}>{updProg.state === 'downloading' ? `下载中 ${updProg.progress}%` : updProg.message || updProg.state}</Text> : null}
          <Btn title={updBusy ? '处理中…' : '下载并安装'} kind="primary" loading={updBusy} onPress={doDownloadUpdate} />
        </View> : null}
      </CompactSheet>
    </Screen>
  );
}

const s = StyleSheet.create({
  themeRow: {flexDirection: 'row'},
  btnRow: {flexDirection: 'row', flexWrap: 'wrap', marginTop: 6},
  hintCenter: {fontSize: 11, textAlign: 'center', marginTop: 10},
});