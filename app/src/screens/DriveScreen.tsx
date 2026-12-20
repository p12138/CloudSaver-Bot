import React, {useEffect, useRef, useState} from 'react';
import {View, Text, TouchableOpacity, StyleSheet, Alert, Clipboard, TextInput, Image, Modal, FlatList} from 'react-native';
import {api} from '../api';
import {useTheme} from '../ThemeContext';
import {tick} from '../haptics';
import {Screen, Card, Btn, PanelHead, SectionTitle, FabMenu, Field, ToastBridge, EmptyState, Skeleton} from '../components';

interface DriveItem { name: string; path: string; fid: string; is_dir: boolean; size?: number; }

export default function DriveScreen({embedded = false}: {embedded?: boolean}) {
  const {theme: t} = useTheme();
  const [roots, setRoots] = useState<string[]>([]);
  const [path, setPath] = useState('');
  const [items, setItems] = useState<DriveItem[]>([]);
  const [msg, setMsg] = useState('');
  const [tone, setTone] = useState<'info' | 'ok' | 'err'>('info');
  const [loading, setLoading] = useState(true);
  const [renameFor, setRenameFor] = useState<DriveItem | null>(null);
  const [newName, setNewName] = useState('');
  // 网盘根目录（B 可配置）
  const [rootInput, setRootInput] = useState('');
  const [rootBusy, setRootBusy] = useState(false);
  // 夸克 Cookie：网盘凭证归到网盘类
  const [quarkCookie, setQuarkCookie] = useState('');
  const [quarkMasked, setQuarkMasked] = useState('未设置');
  const [quarkLen, setQuarkLen] = useState(0);
  const [quarkBusy, setQuarkBusy] = useState(false);
  // 夸克扫码登录：弹窗 + 二维码 + 轮询
  const [qrOpen, setQrOpen] = useState(false);
  const [qrUri, setQrUri] = useState('');
  const [qrMsg, setQrMsg] = useState('');
  const [qrBusy, setQrBusy] = useState(false);
  const [qrError, setQrError] = useState('');
  const qrTimer = useRef<any>(null);
  const qrGen = useRef(0);
  const cacheRef = useRef<Record<string, DriveItem[]>>({});

  const list = (p: string, force = false) => {
    const key = p || '/';
    if (!force && cacheRef.current[key]) { setPath(p); setItems(cacheRef.current[key]); return Promise.resolve(); }
    setLoading(true); return api.get('/api/drive', {path: p}).then((d: any) => {
    setLoading(false);
    if (d.detail) {
      const roots0 = d.allowed_roots || [];
      // 初始路径（/ 或空）不在白名单时，自动切到第一个白名单根；已是根则不重试避免死循环
      if (roots0.length && roots0[0] !== p) { setRoots(roots0); list(roots0[0]); return; }
      setMsg(d.detail); setTone('err'); return;
    }
    setPath(d.path || p); const its = d.items || []; setItems(its); cacheRef.current[key] = its; setRoots(d.allowed_roots || []);
    if ((d.allowed_roots || []).length) setRootInput(d.allowed_roots[0]);
  }).catch((e: any) => {
    setLoading(false);
    const roots0 = e?.data?.allowed_roots || [];
    if (roots0.length) setRootInput(roots0[0]);
    if (roots0.length && roots0[0] !== p) { setRoots(roots0); list(roots0[0]); return; }
    setMsg(e.message || String(e)); setTone('err');
  }); };

  useEffect(() => {
    list('');
    api.get('/api/settings/search').then((d: any) => {
      setQuarkMasked(d.quark?.cookie || '未设置');
      setQuarkLen(Number(d.quark?.length || 0));
    }).catch(() => {});
  }, []);
  useEffect(() => () => { if (qrTimer.current) clearInterval(qrTimer.current); }, []);

  const flash = (m: string, tt: 'info' | 'ok' | 'err' = 'ok') => { setMsg(m); setTone(tt); };

  // 关闭弹窗并停止轮询（generation 自增使在途轮询作废）
  const closeQr = () => {
    qrGen.current++;
    if (qrTimer.current) { clearInterval(qrTimer.current); qrTimer.current = null; }
    setQrOpen(false); setQrBusy(false);
  };

  // 启动扫码：后端返回 base64 PNG 二维码，每 3 秒轮询状态
  const startQr = async () => {
    const gen = ++qrGen.current;
    setQrMsg(''); setQrUri(''); setQrError(''); setQrBusy(true); setQrOpen(true);
    try {
      const d: any = await api.post('/api/quark/login/start');
      if (gen !== qrGen.current) return;
      if (!d?.qr_png) throw new Error(d?.message || '二维码生成失败');
      setQrUri('data:image/png;base64,' + d.qr_png);
      setQrMsg('用夸克 App 扫码，3 分钟内有效');
      if (qrTimer.current) clearInterval(qrTimer.current);
      qrTimer.current = setInterval(async () => {
        try {
          const s: any = await api.get('/api/quark/login/status');
          if (gen !== qrGen.current) return;
          if (s?.ok && s.status === 'waiting') return;
          if (s?.ok && s.status === 'confirmed') {
            closeQr();
            api.get('/api/settings/search').then((d: any) => {
              setQuarkMasked(d.quark?.cookie || s.cookie_masked || '已配置');
              setQuarkLen(Number(d.quark?.length || 1));
            }).catch(() => { setQuarkMasked(s.cookie_masked || '已配置'); setQuarkLen(1); });
            flash('扫码登录成功，Cookie 已保存');
            return;
          }
          closeQr();
          const em = s?.message || (
            s?.status === 'expired' ? '二维码已过期，请重新扫码' :
            s?.status === 'no_cookie' ? '登录成功但未获取到 Cookie，请重试' :
            s?.status === 'canceled' ? '已取消登录，请重新扫码' : '扫码登录失败，请重试');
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

  const share = async (item: DriveItem) => {
    try {
      const d = await api.post('/api/drive/share', {path: item.path});
      const text = d.passcode ? `${d.share_url} 提取码 ${d.passcode}` : d.share_url;
      Clipboard.setString(text);
      setMsg(`分享链接已复制：${text}`);
    } catch (e: any) { setMsg(e.message || String(e)); }
  };

  const del = (item: DriveItem) => {
    Alert.alert('删除', `确定删除「${item.name}」？文件将进入回收站。`, [
      {text: '取消', style: 'cancel'},
      {text: '删除', style: 'destructive', onPress: async () => {
        try {
          await api.post('/api/drive/delete', {path: item.path});
          Alert.alert('二次确认', '再确认一次才会真正删除（进回收站）。', [
            {text: '取消', onPress: () => api.post('/api/drive/delete/cancel')},
            {text: '确认删除', style: 'destructive', onPress: async () => {
              try { const d = await api.post('/api/drive/delete/confirm'); setMsg(d.message); list(path, true); }
              catch (e: any) { setMsg(e.message || String(e)); }
            }},
          ]);
        } catch (e: any) { setMsg(e.message || String(e)); }
      }},
    ]);
  };

  const doRename = async () => {
    if (!renameFor || !newName.trim()) return;
    try { const d = await api.post('/api/drive/rename', {path: renameFor.path, new_name: newName.trim()});
      setMsg(d.message); setRenameFor(null); list(path, true);
    } catch (e: any) { setMsg(e.message || String(e)); }
  };

  const fmtSize = (n?: number) => {
    if (!n) return '';
    if (n < 1024) return `${n} B`;
    if (n < 1048576) return `${(n / 1024).toFixed(1)} KB`;
    if (n < 1073741824) return `${(n / 1048576).toFixed(1)} MB`;
    return `${(n / 1073741824).toFixed(2)} GB`;
  };

  const renderItem = ({item}: {item: DriveItem}) => (
    <DirRow item={item} t={t} fmtSize={fmtSize}
      onOpen={() => item.is_dir && list(item.path)}
      onShare={() => share(item)}
      onRename={() => { setRenameFor(item); setNewName(item.name); }}
      onDel={() => del(item)}
      renaming={renameFor?.fid === item.fid}
      newName={newName}
      onNewName={setNewName}
      onRenameOk={doRename} />
  );

  return (
    <View style={s.root}>
      <Screen title="网盘管理" embedded={embedded} scroll={false}>
        <FlatList
          style={{flex: 1}}
          contentContainerStyle={[{padding: 14, paddingBottom: 72}, !embedded ? {paddingTop: 72} : null]}
          data={items}
          renderItem={renderItem}
          keyExtractor={(it, idx) => it.fid || String(idx)}
          initialNumToRender={12}
          maxToRenderPerBatch={12}
          windowSize={7}
          removeClippedSubviews
          ListHeaderComponent={<>
        <PanelHead eyebrow="Quark Drive" title="网盘管理"
          desc="浏览夸克网盘目录、分享、重命名与删除。" />

        {/* 夸克网盘 Cookie：凭证归到网盘类 */}
        <SectionTitle>夸克 Cookie</SectionTitle>
        <Card glow>
          <View style={s.cookieHead}>
            <View style={[s.cookieDot, {backgroundColor: quarkLen > 0 ? t.ok : t.gold}]} />
            <Text style={[s.cookieStatus, {color: t.textDim}]}>
              {quarkLen > 0 ? `已配置（长度 ${quarkLen}，${quarkMasked}）` : '未配置 Cookie'}
            </Text>
          </View>
          <Text style={[s.cookieHint, {color: t.muted}]}>
            从浏览器 pan.quark.cn 复制整段 Cookie 粘贴到下方；留空保存表示不修改。
          </Text>
          <Field label="Cookie（整段粘贴）" value={quarkCookie} onChange={setQuarkCookie}
            placeholder={quarkMasked} multiline />
          <Btn title="扫码登录（夸克 App）" kind="primary" onPress={startQr} />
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

        <SectionTitle>网盘根目录</SectionTitle>
        <Card>
          <Field label="根目录" value={rootInput} onChange={setRootInput} placeholder="/来自：分享/影视" />
          <Text style={[s.cookieHint, {color: t.muted}]}>填你夸克网盘里实际存在的目录；换过网盘账号后在此修改。</Text>
          <Btn title="保存并进入" kind="primary" loading={rootBusy} onPress={async () => {
            const p = rootInput.trim();
            if (!p) { flash('请先填写根目录', 'err'); return; }
            setRootBusy(true);
            try {
              const d: any = await api.post('/api/settings/drive-root', {path: p});
              setRoots(d.allowed_roots || [p]); flash('网盘根目录已保存：' + d.root);
              list(d.root || p);
            } catch (e: any) { flash(e.message || String(e), 'err'); }
            setRootBusy(false);
          }} />
        </Card>
        <SectionTitle>目录浏览</SectionTitle>
        <View style={s.pathWrap}>
          <View style={s.pathBar}>
            <Text style={[s.path, {color: t.text}]}>📂 {path || '/'}</Text>
            <Btn title="上一级" onPress={() => {
              const parent = path.replace(/\/?[^/]+$/, '') || '/';
              list(parent || '/');
            }} />
          </View>
          {roots.length ? <Text style={[s.roots, {color: t.muted}]}>白名单：{roots.join('、')}</Text> : null}
        </View>

        <SectionTitle>目录 · {items.length} 项</SectionTitle>
        </>}
          ListFooterComponent={loading ? <Skeleton rows={4} /> : (!loading && items.length === 0
            ? <EmptyState icon="▣" title="这个目录是空的" desc="暂无文件，或当前目录无法访问。" compact /> : null)}
        />
        <ToastBridge text={msg} tone={tone} />

      </Screen>
      <Modal visible={qrOpen} transparent animationType="fade" onRequestClose={closeQr}>
        <TouchableOpacity activeOpacity={1} onPress={closeQr} style={[s.qrMask, {backgroundColor: t.dark ? 'rgba(0,0,0,.6)' : 'rgba(0,0,0,.42)'}]} />
        <View style={[s.qrBox, {backgroundColor: t.dark ? '#1A1A1A' : '#FFFFFF', borderColor: t.glassBorder}]}>
          <Text style={[s.qrTitle, {color: t.text}]}>夸克扫码登录</Text>
          {qrUri ? <Image source={{uri: qrUri}} style={s.qrImg} /> : null}
          <Text style={[s.qrTip, {color: t.muted}]}>{qrMsg || (qrBusy ? '正在获取二维码…' : '')}</Text>
          {qrError ? (
            <View style={s.qrErrBox}>
              <Text style={[s.qrErr, {color: t.danger}]}>{qrError}</Text>
              <Text style={[s.qrGuide, {color: t.muted}]}>本机后端可能未联网或无法访问夸克，可到「设置 → 服务器地址」切换到远程后端（如 NAS 域名）后再点扫码。</Text>
            </View>
          ) : null}
          <View style={s.qrBtnRow}>
            {qrError ? <Btn title="重试" kind="primary" onPress={startQr} /> : null}
            <Btn title="关闭" kind="glass" onPress={closeQr} />
          </View>
        </View>
      </Modal>
      <FabMenu actions={[
        {label: '刷新', icon: '↻', onPress: () => list(path, true)},
        {label: '根目录', icon: '⌂', onPress: () => list('')},
        {label: '复制路径', icon: '⧉', onPress: () => { Clipboard.setString(path || '/'); setMsg('路径已复制'); }},
      ]} />
    </View>
  );
}

/** 文件/目录行：图标徽标 + 名称 + 大小（目录可点进入） */
// 轻量目录行：memo 稳定组件类型；去掉 Card 的毛玻璃/阴影/elevation（109 项时那是主要卡顿源）
const DirRow = React.memo((p: {
  item: DriveItem; t: any; fmtSize: (n?: number) => string;
  onOpen: () => void; onShare: () => void; onRename: () => void; onDel: () => void;
  renaming: boolean; newName: string; onNewName: (v: string) => void; onRenameOk: () => void;
}) => (
  <View style={s.dirRow}>
    <FileRow item={p.item} onPress={p.onOpen} t={p.t} fmtSize={p.fmtSize} />
    <View style={s.btnRow}>
      <Btn title="分享" kind="glass" onPress={p.onShare} />
      <Btn title="重命名" onPress={p.onRename} />
      <Btn title="删除" kind="danger" onPress={p.onDel} />
    </View>
    {p.renaming ? <View style={s.rename}>
      <TextInput style={[s.input, {backgroundColor: p.t.inputBg, color: p.t.text, borderColor: p.t.line}]}
        value={p.newName} onChangeText={p.onNewName} />
      <Btn title="确定" kind="primary" onPress={p.onRenameOk} />
    </View> : null}
  </View>
));

function FileRow({item, onPress, t, fmtSize}: {
  item: DriveItem; onPress: () => void; t: any; fmtSize: (n?: number) => string;
}) {
  return (
    <TouchableOpacity onPressIn={() => { if (item.is_dir) tick(6); }} onPress={onPress} disabled={!item.is_dir} activeOpacity={0.75} style={s.rowHead}>
      <View style={[s.fileIcon, {backgroundColor: t.dark ? 'rgba(79,209,197,.12)' : 'rgba(14,156,143,.10)'}]}>
        <Text style={{fontSize: 20}}>{item.is_dir ? '📁' : '🎞'}</Text>
      </View>
      <View style={s.rowMeta}>
        <Text style={[s.name, {color: t.text}]} numberOfLines={1}>{item.name}</Text>
        <Text style={[s.size, {color: t.muted}]}>{item.is_dir ? '文件夹' : fmtSize(item.size)}</Text>
      </View>
    </TouchableOpacity>
  );
}

const s = StyleSheet.create({
  root: {flex: 1},
  pathWrap: {paddingVertical: 4},
  pathBar: {flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between'},
  path: {fontSize: 14, fontWeight: '600', flex: 1},
  roots: {fontSize: 11, marginTop: 8},
  rowHead: {flexDirection: 'row', alignItems: 'center', marginBottom: 10},
  fileIcon: {width: 40, height: 40, borderRadius: 10, alignItems: 'center', justifyContent: 'center', marginRight: 10},
  rowMeta: {flex: 1},
  name: {fontSize: 15, fontWeight: '700'},
  size: {fontSize: 12, marginTop: 3},
  btnRow: {gap: 28, flexDirection: 'row', flexWrap: 'wrap', marginTop: 20, marginBottom: 20},
  cookieHead: {flexDirection: 'row', alignItems: 'center', marginBottom: 6},
  dirRow: {paddingVertical: 2},
  cookieDot: {width: 9, height: 9, borderRadius: 5, marginRight: 8},
  cookieStatus: {fontSize: 13, fontWeight: '600'},
  cookieHint: {fontSize: 12, lineHeight: 18, marginBottom: 8},
  rename: {flexDirection: 'row', marginTop: 10, alignItems: 'center'},
  input: {flex: 1, borderWidth: 1, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 8, marginRight: 8},
  qrMask: {position: 'absolute', top: 0, left: 0, right: 0, bottom: 0},
  qrBox: {position: 'absolute', left: 30, right: 30, top: '32%', borderRadius: 18, borderWidth: 1,
    padding: 20, alignItems: 'center'},
  qrTitle: {fontSize: 16, fontWeight: '700', marginBottom: 14},
  qrImg: {width: 220, height: 220, backgroundColor: '#fff', borderRadius: 12, marginBottom: 12},
  qrTip: {fontSize: 12, textAlign: 'center', marginBottom: 14},
  qrErrBox: {width: '100%', marginTop: 4, marginBottom: 10},
  qrErr: {fontSize: 12, textAlign: 'center'},
  qrGuide: {fontSize: 11, lineHeight: 17, textAlign: 'center', marginTop: 6},
  qrBtnRow: {flexDirection: 'row', gap: 28, marginTop: 16},
});