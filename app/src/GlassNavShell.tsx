// GlassNavShell.tsx —— 新版 App 主壳（最终确认版 + 4 条修正）
// 无顶部导航；追更 / 网盘管理直接内嵌在当前 Tab（无二级页跳转）；
// 左滑删除方案 1（红块紧贴目录右缘、上下平齐）；果冻开关无横纹；海报加载不闪。
import React, {useEffect, useRef, useState} from 'react';
import {
  Animated, Clipboard, Easing, FlatList, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View,
} from 'react-native';
import {useNavigation} from '@react-navigation/native';
import {useSafeAreaInsets} from 'react-native-safe-area-context';
import {useTheme} from './ThemeContext';
import {tick} from './haptics';
import {api} from './api';
import {LiquidBackdrop} from './liquid';
import {Btn, Field, Toggle, ToastBridge, CompactSheet} from './components';
import ActionProgressButton from './ActionProgressButton';
import GlassDock from './GlassDock';
import MediaLibraryScreen from './screens/MediaLibraryScreen';
import PlayerScreen from './screens/PlayerScreen';
import GlassSelectMenu from './GlassSelectMenu';
import SwipeDeleteRow from './SwipeDeleteRow';
import HoldConfirm from './HoldConfirm';
import SearchLoading from './SearchLoading';
import LibraryPosters from './LibraryPosters';
import SettingsAccordion from './SettingsAccordion';
import DriveSettingsSheet from './DriveSettingsSheet';
import {glassLensStyle} from './GlassBottomBar';

interface WatchItem { keyword: string; save_path: string; enabled: boolean; max_new_per_run: number; mode: string; source?: string; }
interface DriveItem { name: string; path: string; fid: string; is_dir: boolean; size?: number; }

export default function GlassNavShell() {
  const {theme: t} = useTheme();
  const navigation = useNavigation();
  const insets = useSafeAreaInsets();
  const topPad = Platform.OS === 'ios' ? insets.top : 0;

  const [tab, setTab] = useState(2);
  const [immersive, setImmersive] = useState(false);
  const [playerSource, setPlayerSource] = useState<string | null>(null);
  // 追更
  const [watchItems, setWatchItems] = useState<WatchItem[]>([]);
  const [addWatchOpen, setAddWatchOpen] = useState(false);
  const [wKw, setWKw] = useState('');
  const [wPath, setWPath] = useState('');
  const [wMax, setWMax] = useState('3');
  const [wBusy, setWBusy] = useState(false);
  const [delWatchKw, setDelWatchKw] = useState<string | null>(null);

  // 网盘
  const [driveItems, setDriveItems] = useState<DriveItem[]>([]);
  const [drivePath, setDrivePath] = useState('');
  const [driveAllowed, setDriveAllowed] = useState<string[]>([]);
  const [delTarget, setDelTarget] = useState<DriveItem | null>(null);
  const [driveCfgOpen, setDriveCfgOpen] = useState(false);
  const [renameFor, setRenameFor] = useState<string | null>(null);
  const [renameText, setRenameText] = useState('');

  // 搜索
  const [keyword, setKeyword] = useState('');
  const [searchData, setSearchData] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<{[k: number]: boolean}>({});
  const [saving, setSaving] = useState<number | null>(null);

  const [msg, setMsg] = useState('');
  const [tone, setTone] = useState<'info' | 'ok' | 'err'>('info');
  const [posterMode, setPosterMode] = useState<'wish' | 'daily'>('wish');
  const [posterTag, setPosterTag] = useState('热门');

  const searchInputRef = useRef<TextInput>(null);
  const scrollRef = useRef<ScrollView>(null);
  const flash = (m: string, tt: 'info' | 'ok' | 'err' = 'info') => { setMsg(m); setTone(tt); };

  const switchTab = (j: number) => {
    if (j === tab) {
      // 再次点击中间项：从嵌入播放器回到媒体库列表
      if (j === 2) { setImmersive(false); setPlayerSource(null); }
      return;
    }
    tick(8);
    setImmersive(false);
    // 直接切页 + 原生驱动 120ms 淡入；不再串行等 JS 动画回调，避免切换顿挫与空帧
    setTab(j);
    scrollRef.current?.scrollTo?.({y: 0, animated: false});
  };

  // ---------------- 数据加载 ----------------
  const loadWatch = () => api.get('/api/watch').then((d: any) => setWatchItems(d.items || [])).catch(() => {});
  const loadDrive = (p = '') => api.get('/api/drive', {path: p}).then((d: any) => {
    if (d.detail) {
      const roots0 = d.allowed_roots || [];
      if (roots0.length && roots0[0] !== p) { loadDrive(roots0[0]); return; }
      return;
    }
    setDriveAllowed(d.allowed_roots || []);
    const nextPath = d.path || p;
    setDrivePath(nextPath);
    setDriveItems(d.items || []);
  }).catch((e: any) => {
    const roots0 = e?.data?.allowed_roots || [];
    if (roots0.length && roots0[0] !== p) { loadDrive(roots0[0]); return; }
    flash(e?.message || '网盘加载失败', 'err');
  });
  useEffect(() => { loadWatch(); loadDrive(); }, []);

  const rootDir = driveAllowed.length ? driveAllowed[0] : '';

  // ---------------- 搜索 ----------------
  const doSearch = async () => {
    const kw = keyword.trim();
    setMsg('');
    if (!kw) { flash('先输入片名', 'err'); return; }
    setSearchData(null); setSaved({});
    setKeyword(kw); setBusy(true);
    try {
      const d = await api.post('/api/search', {keyword: kw});
      setSearchData(d);
      if (tab !== 0) setTab(0);
      if (!d.results?.length) flash('没搜到资源', 'info');
    } catch (e: any) { flash(e.message || String(e), 'err'); }
    finally { setBusy(false); }
  };

  const saveResult = async (index: number) => {
    if (saving !== null) { flash('还有转存正在进行，请稍候', 'info'); throw new Error('busy'); }
    setSaving(index);
    try {
      const d = await api.post('/api/save', {keyword: keyword.trim(), index});
      setSaved(prev => ({...prev, [index]: true}));
      flash(d.message || '已保存', 'ok'); tick(12);
      return d;
    } catch (e: any) { flash(e.message || String(e), 'err'); throw e; }
    finally { setSaving(null); }
  };

  // ---------------- 追更管理（内嵌，无二级页） ----------------
  const addWatch = async () => {
    if (!wKw.trim()) { flash('关键词不能为空', 'err'); return; }
    setWBusy(true);
    try {
      await api.post('/api/watch', {
        keyword: wKw.trim(), save_path: wPath.trim(), source: 'auto',
        max_new_per_run: Math.max(1, Number(wMax) || 3), enabled: true, mode: 'keyword',
      });
      setWKw(''); setWPath(''); setAddWatchOpen(false); flash('已添加追更', 'ok'); loadWatch();
    } catch (e: any) { flash(e.message || String(e), 'err'); }
    finally { setWBusy(false); }
  };

  const toggleWatch = async (it: WatchItem) => {
    try {
      await api.post('/api/watch', {
        keyword: it.keyword, save_path: it.save_path, source: it.source || 'auto',
        max_new_per_run: it.max_new_per_run, enabled: !it.enabled, mode: it.mode,
      });
      loadWatch();
    } catch (e: any) { flash(e.message || String(e), 'err'); }
  };

  const runRule = async (kw: string) => {
    flash(`正在追更「${kw}」…`, 'info');
    try {
      const d = await api.post(`/api/watch/${encodeURIComponent(kw)}/run`);
      flash(d.note || (d.ok ? '追更完成' : '追更失败'), d.ok === false ? 'err' : 'ok');
      loadWatch(); loadDrive(drivePath);
      if (d.ok === false) throw new Error(d.note || '追更失败');
      return d;
    } catch (e: any) { flash(e.message || String(e), 'err'); throw e; }
  };

  const removeWatch = async (kw: string) => {
    try {
      await api.del(`/api/watch/${encodeURIComponent(kw)}`);
      flash('已删除追更', 'ok'); loadWatch();
    } catch (e: any) { flash(e.message || String(e), 'err'); }
  };

  // ---------------- 网盘管理（内嵌，无二级页） ----------------
  const doDelete = async (item: DriveItem) => {
    try {
      await api.post('/api/drive/delete', {path: item.path});
      const d: any = await api.post('/api/drive/delete/confirm');
      flash(d.message || '删除已提交', 'ok');
      loadDrive(drivePath);
    } catch (e: any) { flash(e.message || String(e), 'err'); }
  };

  const shareDrive = async (item: DriveItem) => {
    try {
      const d = await api.post('/api/drive/share', {path: item.path});
      const text = d.passcode ? `${d.share_url} 提取码 ${d.passcode}` : d.share_url;
      Clipboard.setString(text);
      flash(`分享链接已复制：${text}`, 'ok');
    } catch (e: any) { flash(e.message || String(e), 'err'); }
  };

  const doRename = async (item: DriveItem) => {
    if (!renameText.trim()) return;
    try {
      const d = await api.post('/api/drive/rename', {path: item.path, new_name: renameText.trim()});
      flash(d.message || '已重命名', 'ok');
      setRenameFor(null); loadDrive(drivePath);
    } catch (e: any) { flash(e.message || String(e), 'err'); }
  };

  const goUp = () => {
    const cur = drivePath || rootDir || '/';
    const parent = cur.replace(/\/?[^/]+$/, '') || rootDir || '/';
    loadDrive(parent);
  };

  // 方案 A：网盘列表行轻量玻璃样式（去 shadowRadius 14 阴影，保留同款半透底 + 细边）
  const driveLiteStyle = t.dark
    ? {backgroundColor: 'rgba(26,46,66,.74)', borderWidth: 1, borderColor: 'rgba(255,214,176,.28)'}
    : {backgroundColor: 'rgba(255,255,255,.82)', borderWidth: 1, borderColor: 'rgba(255,255,255,.98)'};

  return (
    <View style={[s.root, {backgroundColor: t.bg}]}>
      <LiquidBackdrop />

      {tab === 3 ? (
        <FlatList
          style={{flex: 1}}
          contentContainerStyle={{paddingTop: topPad + 18, paddingHorizontal: 18, paddingBottom: 170}}
          data={driveItems}
          keyExtractor={(it, i) => it.fid || it.path || String(i)}
          initialNumToRender={8}
          maxToRenderPerBatch={6}
          windowSize={5}
          removeClippedSubviews
          showsVerticalScrollIndicator={false}
          keyboardShouldPersistTaps="handled"
          ListHeaderComponent={
            <View>
              <Text style={[s.kicker, {color: '#E86A0C'}]}>QUARK DRIVE</Text>
              <Text style={[s.pageTitle, {color: t.text}]}>网盘</Text>
              <View style={[s.pathBar, driveLiteStyle]}>
                <Text style={[s.pathTxt, {color: t.text}]} numberOfLines={1}>📂 {drivePath || rootDir || '/'}</Text>
              </View>
              <View style={s.toolbar}>
                <Btn title="上一级" kind="glass" compact lite onPress={goUp} />
                <Btn title="刷新" kind="glass" compact lite onPress={() => loadDrive(drivePath)} />
                <Btn title="Cookie / 根目录" kind="glass" compact lite onPress={() => setDriveCfgOpen(true)} />
                <Btn title="根目录" kind="default" compact lite onPress={() => rootDir && loadDrive(rootDir)} />
              </View>
              <Text style={[s.meta, {color: t.muted, marginBottom: 8}]}>左滑露出实色红「删除」或长按目录删除；分享、重命名可直接在条目下操作。</Text>
            </View>
          }
          ListEmptyComponent={<Text style={[s.meta, {color: t.muted, marginVertical: 10}]}>这个目录是空的</Text>}
          ListFooterComponent={<Text style={[s.honest, {color: t.muted}]}>CloudSaver · 极光玻璃 · 暖橙强调</Text>}
          renderItem={({item: it, index: i}) => {
            const key = it.fid || it.path || String(i);
            const isRenaming = renameFor === key;
            return (
              <SwipeDeleteRow onDelete={() => { tick(8); setDelTarget(it); }}>
                <View style={[s.driveFront, driveLiteStyle]}>
                  <Pressable onPress={() => it.is_dir && loadDrive(it.path)}
                    onLongPress={() => { tick(12); setDelTarget(it); }} delayLongPress={350}
                    style={s.driveMain}>
                    <Text style={[s.indexChip, {color: '#E86A0C', marginRight: 10}]}>{it.is_dir ? '◫' : '▤'}</Text>
                    <View style={{flex: 1}}>
                      <Text style={[s.resultTitle, {color: t.text}]} numberOfLines={1}>{it.name}</Text>
                      <Text style={[s.meta, {color: t.muted}]}>{it.is_dir ? '目录' : (it.size ? String(it.size) : '文件')}</Text>
                    </View>
                  </Pressable>
                  <View style={s.driveActions}>
                    <Btn title="分享" kind="glass" compact lite onPress={() => shareDrive(it)} />
                    <Btn title="重命名" kind="default" compact lite onPress={() => { setRenameFor(isRenaming ? null : key); setRenameText(it.name); }} />
                  </View>
                  {isRenaming ? (
                    <View style={s.renameRow}>
                      <TextInput style={[s.renameInput, {color: t.text, borderColor: t.line}]} value={renameText} onChangeText={setRenameText} />
                      <Btn title="确定" kind="primary" compact lite onPress={() => doRename(it)} />
                    </View>
                  ) : null}
                </View>
              </SwipeDeleteRow>
            );
          }}
        />
      ) : tab !== 2 ? (
        <Animated.ScrollView
          ref={scrollRef as any}
          style={{flex: 1}}
          contentContainerStyle={{paddingTop: topPad + 18, paddingHorizontal: 18, paddingBottom: 170}}
          showsVerticalScrollIndicator={false}
          keyboardShouldPersistTaps="handled">
          <View>
            {tab === 0 ? (
            <View>
              <View style={[s.searchPill, glassLensStyle(t.dark)]}>
                <TextInput
                  ref={searchInputRef}
                  value={keyword}
                  onChangeText={setKeyword}
                  placeholder="搜索片名 / 关键词"
                  placeholderTextColor={t.muted}
                  style={[s.searchInput, {color: t.text}]}
                  returnKeyType="search"
                  onSubmitEditing={doSearch}
                  autoCorrect={false}
                />
                <Btn title="搜索" kind="default" compact onPress={doSearch} />
              </View>

              <Text style={[s.kicker, {color: '#E86A0C'}]}>YOUR LIBRARY</Text>
              <Text style={[s.pageTitle, {color: t.text}]}>片库</Text>
              <Text style={[s.desc, {color: t.muted}]}>上方搜资源转存；下方直接切换浏览我的想看与每日推荐。</Text>

              <View style={s.miniRow}>
                <Pressable onPress={() => { tick(8); setPosterMode('wish'); setSearchData(null); }}
                  style={[s.miniCard, glassLensStyle(t.dark), posterMode === 'wish' && s.miniOn]}>
                  <Text style={s.miniBadge}>想看</Text>
                  <Text style={[s.miniTitle, posterMode === 'wish' && {color: '#E86A0C'}]}>我的想看</Text>
                  <Text style={[s.miniSub, {color: t.muted}]}>豆瓣想看 · 直接展示</Text>
                </Pressable>
                <Pressable onPress={() => { tick(8); setPosterMode('daily'); setSearchData(null); }}
                  style={[s.miniCard, glassLensStyle(t.dark), posterMode === 'daily' && s.miniOn]}>
                  <Text style={s.miniBadge}>推荐</Text>
                  <Text style={[s.miniTitle, posterMode === 'daily' && {color: '#E86A0C'}]}>每日推荐</Text>
                  <Text style={[s.miniSub, {color: t.muted}]}>每日榜单 · 直接展示</Text>
                </Pressable>
              </View>

              {searchData ? (
                <View style={{marginTop: 8}}>
                  <View style={s.resHead}>
                    <Text style={[s.section, {color: t.muted, flex: 1, marginTop: 0}]}>搜索结果 · {searchData.movie?.title || searchData.title || keyword}</Text>
                    <Btn title="收起搜索结果" kind="glass" compact onPress={() => setSearchData(null)} />
                  </View>
                  {(searchData.results || []).slice(0, 12).map((r: any) => (
                    <View key={r.index} style={[s.resultCard, glassLensStyle(t.dark)]}>
                      <Pressable style={{flex: 1}} onPress={() => (navigation as any).navigate('Hero', {data: searchData, keyword})}>
                        <Text style={[s.indexChip, {color: '#E86A0C'}]}>#{String(r.index).padStart(2, '0')}</Text>
                        <Text style={[s.resultTitle, {color: t.text}]} numberOfLines={2}>{r.title}</Text>
                        <Text style={[s.meta, {color: t.muted}]} numberOfLines={1}>{[r.quality, r.size].filter(Boolean).join(' · ') || '夸克资源'}</Text>
                      </Pressable>
                      <ActionProgressButton compact title={saved[r.index] ? '已转存' : '转存'} task={() => saveResult(r.index)} />
                    </View>
                  ))}
                  {!searchData.results?.length ? <Text style={[s.meta, {color: t.muted, marginVertical: 10}]}>没搜到资源</Text> : null}
                </View>
              ) : null}

              {!searchData ? <LibraryPosters mode={posterMode} activeTag={posterTag} onTagChange={tg => setPosterTag(tg)} /> : null}
            </View>
          ) : null}

          {tab === 1 ? (
            <View>
              <Text style={[s.kicker, {color: '#E86A0C'}]}>WATCHLIST</Text>
              <Text style={[s.pageTitle, {color: t.text}]}>追更</Text>
              <Text style={[s.desc, {color: t.muted}]}>在这里直接新增、启停、追更与删除规则，无需进入二级页。</Text>

              <View style={s.toolbar}>
                <Btn title="＋ 新增追更" kind="primary" compact onPress={() => setAddWatchOpen(true)} />
                <Text style={[s.meta, {color: t.muted, flex: 1, textAlign: 'right'}]}>共 {watchItems.length} 条</Text>
              </View>

              {watchItems.map((it, i) => (
                <View key={it.keyword + i} style={[s.watchCard, glassLensStyle(t.dark)]}>
                  <View style={s.watchTop}>
                    <View style={{flex: 1, paddingRight: 8}}>
                      <Text style={[s.resultTitle, {color: t.text}]}>{it.keyword}</Text>
                      <Text style={[s.meta, {color: t.muted}]}>{it.save_path || '/'} · 每轮 {it.max_new_per_run} 条</Text>
                    </View>
                    <Toggle value={it.enabled} onChange={() => toggleWatch(it)} label="" />
                  </View>
                  <View style={s.watchBtns}>
                    <ActionProgressButton compact title="立即追更" task={() => runRule(it.keyword)} />
                    <Btn compact title="删除" kind="danger" onPress={() => setDelWatchKw(it.keyword)} />
                  </View>
                </View>
              ))}
              {!watchItems.length ? <Text style={[s.meta, {color: t.muted, marginVertical: 10}]}>还没有追更项，点上方「＋ 新增追更」添加</Text> : null}
            </View>
          ) : null}

          {tab === 4 ? (
            <View>
              <Text style={[s.kicker, {color: '#E86A0C'}]}>SYSTEM</Text>
              <Text style={[s.pageTitle, {color: t.text}]}>设置</Text>
              <Text style={[s.desc, {color: t.muted}]}>点击任意一行，在它下方原地展开子内容 / 快捷项。</Text>
              <View style={{marginTop: 14}}>
                <SettingsAccordion
                  onNavigate={route => (navigation as any).navigate(route)}
                  onToast={(m, tt = 'info') => flash(m, tt)}
                />
              </View>
            </View>
          ) : null}

          <Text style={[s.honest, {color: t.muted}]}>CloudSaver · 极光玻璃 · 暖橙强调</Text>
        </View>
        </Animated.ScrollView>
      ) : null}

      {tab === 2 ? (
        playerSource !== null ? (
          <PlayerScreen embedded sourcePath={playerSource} onFullscreenChange={setImmersive} />
        ) : (
          <MediaLibraryScreen onPlay={p => { tick(8); setPlayerSource(p); }} />
        )
      ) : null}

      {!immersive ? <GlassDock tab={tab} onChange={switchTab} /> : null}
      {busy && tab === 0 ? <SearchLoading visible /> : null}
      <GlassSelectMenu />
      <ToastBridge text={msg} tone={tone} />

      {/* 新增追更弹层（内嵌在当前 Tab） */}
      <CompactSheet visible={addWatchOpen} title="新增追更规则" onClose={() => setAddWatchOpen(false)}>
        <Field label="关键词" value={wKw} onChange={setWKw} placeholder="要追的片名/关键词" />
        <Field label="保存目录" value={wPath} onChange={setWPath} placeholder="/来自：分享/影视" />
        <Field label="每轮最多转存" value={wMax} onChange={setWMax} placeholder="3" />
        <Btn title="添加" kind="primary" loading={wBusy} onPress={addWatch} />
      </CompactSheet>

      {/* 网盘设置弹层（内嵌在当前 Tab） */}
      <DriveSettingsSheet visible={driveCfgOpen} currentRoot={rootDir}
        onClose={() => setDriveCfgOpen(false)}
        onRootSaved={root => loadDrive(root)} />

      <HoldConfirm visible={!!delTarget} name={delTarget?.name || ''} title="删除"
        onCancel={() => setDelTarget(null)}
        onDone={() => { const it = delTarget; setDelTarget(null); if (it) doDelete(it); }} />

      <HoldConfirm visible={!!delWatchKw} name={delWatchKw || ''} title="删除追更"
        desc="删除后这条追更规则会一起移除。按住圆形按钮 1.5 秒确认。"
        onCancel={() => setDelWatchKw(null)}
        onDone={() => { const k = delWatchKw; setDelWatchKw(null); if (k) removeWatch(k); }} />
    </View>
  );
}

const s = StyleSheet.create({
  root: {flex: 1, overflow: 'hidden'},
  searchPill: {flexDirection: 'row', alignItems: 'center', paddingLeft: 16, paddingRight: 6, minHeight: 52, marginBottom: 14, paddingVertical: 4},
  searchInput: {flex: 1, fontSize: 14, fontWeight: '600', padding: 0, height: 42, marginRight: 8},
  kicker: {fontSize: 10, fontWeight: '800', letterSpacing: 1.8},
  pageTitle: {fontSize: 28, fontWeight: '900', letterSpacing: -0.8, marginTop: 2},
  desc: {fontSize: 12, lineHeight: 18, marginTop: 6},
  section: {fontSize: 11, fontWeight: '800', marginTop: 14, marginBottom: 8, letterSpacing: 0.6},
  miniRow: {flexDirection: 'row', gap: 10, marginTop: 14, marginBottom: 12},
  miniCard: {flex: 1, paddingHorizontal: 14, paddingVertical: 12, borderRadius: 20},
  miniOn: {borderColor: 'rgba(255,122,26,.7)'},
  miniBadge: {alignSelf: 'flex-start', fontSize: 10, fontWeight: '800', color: '#E86A0C', backgroundColor: 'rgba(255,138,58,.14)', borderRadius: 999, paddingHorizontal: 8, paddingVertical: 2, overflow: 'hidden'},
  miniTitle: {fontSize: 17, fontWeight: '900', color: '#10243A', marginTop: 7},
  miniSub: {fontSize: 11, marginTop: 3},
  resHead: {flexDirection: 'row', alignItems: 'center', gap: 8},
  resultCard: {flexDirection: 'row', alignItems: 'center', padding: 12, marginBottom: 9},
  toolbar: {flexDirection: 'row', alignItems: 'center', flexWrap: 'nowrap', gap: 8, marginVertical: 10},
  watchCard: {padding: 14, marginBottom: 10},
  watchTop: {flexDirection: 'row', alignItems: 'center'},
  watchBtns: {flexDirection: 'row', alignItems: 'center', gap: 10, marginTop: 8},
  pathBar: {paddingHorizontal: 14, paddingVertical: 10, marginTop: 12, borderRadius: 14},
  pathTxt: {fontSize: 13, fontWeight: '700'},
  driveFront: {flexDirection: 'column', paddingHorizontal: 12, paddingVertical: 10, marginBottom: 0, borderRadius: 16},
  driveMain: {flexDirection: 'row', alignItems: 'center'},
  driveActions: {flexDirection: 'row', gap: 8, marginTop: 8},
  renameRow: {flexDirection: 'row', alignItems: 'center', gap: 8, marginTop: 8},
  renameInput: {flex: 1, borderWidth: 1, borderRadius: 10, paddingHorizontal: 10, paddingVertical: 6, fontSize: 13},
  indexChip: {fontSize: 11, fontWeight: '800'},
  resultTitle: {fontSize: 14, fontWeight: '800', lineHeight: 19, marginTop: 2},
  meta: {fontSize: 11, marginTop: 2},
  honest: {fontSize: 10, lineHeight: 15, marginTop: 18, opacity: 0.75},
});
