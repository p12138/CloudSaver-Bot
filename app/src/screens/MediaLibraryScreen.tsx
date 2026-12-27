// MediaLibraryScreen.tsx —— P2 海报墙 + P1 文件浏览兼容
import React, {useCallback, useEffect, useState} from 'react';
import {
  FlatList, Image, Modal, Pressable, ScrollView, StyleSheet, Text, TextInput, View,
} from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import {useTheme} from '../ThemeContext';
import {api, MediaFileItem, MediaItem, MediaScrapeResult, MediaStateResult} from '../api';
import {LiquidBackdrop} from '../liquid';
import {Btn} from '../components';
import {glassLensStyle} from '../GlassBottomBar';
import {formatBytes, joinMediaPath, normalizeMediaPath, parentMediaPath} from '../player/mediaLibrary';
import {
  filterMediaItems, formatTime, MEDIA_FILTERS, MediaFilter,
  sourceBadge,
} from '../player/mediaWall';
import {effectiveItemProgress} from '../player/progressWriteback';
import MediaDetailSheet from './MediaDetailSheet';

interface Props {
  onPlay: (path: string) => void;
}

const PROGRESS_PREFIX = '@cloudsaver/player/progress/v1/';

// 夸克云共享目录偶发同名重复条目，按 path 去重兜底，避免 React key 冲突告警。
function dedupeByPath<T extends {path?: string}>(rows?: T[] | null): T[] {
  const seen = new Set<string>();
  return (rows || []).filter(x => {
    const k = String(x && x.path ? x.path : '');
    if (seen.has(k)) return false;
    seen.add(k);
    return true;
  });
}

export default function MediaLibraryScreen({onPlay}: Props) {
  const {theme: t} = useTheme();
  const [mode, setMode] = useState<'wall' | 'files'>('wall');
  // 海报墙
  const [items, setItems] = useState<MediaItem[]>([]);
  const [filter, setFilter] = useState<MediaFilter>('all');
  const [q, setQ] = useState('');
  const [scraping, setScraping] = useState(false);
  const [scrapeRes, setScrapeRes] = useState<MediaScrapeResult | null>(null);
  const [detail, setDetail] = useState<MediaItem | null>(null);
  const [remoteState, setRemoteState] = useState<MediaStateResult | null>(null);
  // P1 文件浏览
  const [path, setPath] = useState('/');
  const [recursive, setRecursive] = useState(true);
  const [files, setFiles] = useState<MediaFileItem[]>([]);
  const [dirs, setDirs] = useState<MediaFileItem[]>([]);
  const [fileFilter, setFileFilter] = useState('');
  const [loading, setLoading] = useState(false);
  const [msg, setMsg] = useState('');

  const loadProgress = useCallback(async () => {
    try {
      const keys = await AsyncStorage.getAllKeys();
      const map: {[uri: string]: number} = {};
      for (const k of keys || []) {
        if (!k.startsWith(PROGRESS_PREFIX)) continue;
        const raw = await AsyncStorage.getItem(k);
        if (!raw) continue;
        try {
          const o = JSON.parse(raw);
          if (Number(o && o.time) > 0) {
            map[decodeURIComponent(k.slice(PROGRESS_PREFIX.length))] = Number(o.time);
          }
        } catch (_) {}
      }
      return map;
    } catch (_) {
      return {};
    }
  }, []);

  const loadItems = useCallback(async () => {
    setLoading(true);
    try {
      const [d, st] = await Promise.all([api.mediaItems(), api.mediaState().catch(() => null)]);
      setRemoteState(st);
      const local = await loadProgress();
      const enriched = (d.items || []).map(it => ({
        ...it,
        progress: effectiveItemProgress(it.files, st, local, Number(it.progress) || 0),
      }));
      setItems(enriched);
    } catch (e: any) {
      setMsg(e.message || String(e));
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, [loadProgress]);

  useEffect(() => { loadItems(); }, [loadItems]);

  const load = useCallback(async (p: string, rec: boolean) => {
    setLoading(true);
    setMsg('');
    try {
      const d = await api.mediaFiles(p, rec);
      setFiles(dedupeByPath(d.items));
      setDirs(dedupeByPath(d.dirs));
      if (d.error) setMsg(d.error);
    } catch (e: any) {
      setMsg(e.message || String(e));
      setFiles([]);
      setDirs([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { if (mode === 'files') load(path, recursive); }, [mode, path, recursive, load]);

  const doScrape = async () => {
    setScraping(true);
    setMsg('');
    try {
      const d = await api.mediaScrape('/', true);
      setScrapeRes(d);
      setMsg(`刮削完成：豆瓣 ${d.douban} · TMDB ${d.tmdb} · 待确认 ${d.unmatched}`);
      await loadItems();
    } catch (e: any) {
      setMsg(e.message || String(e));
    } finally {
      setScraping(false);
    }
  };

  const shown = filterMediaItems(items, filter, q);
  const continuing = items.filter(x => x.progress && x.progress > 0);
  const shownFiles = fileFilter.trim()
    ? files.filter(x => x.name.toLowerCase().indexOf(fileFilter.trim().toLowerCase()) >= 0)
    : files;

  const renderCard = (it: MediaItem) => {
    const uri = it.poster_key ? api.mediaPosterUrl(it.poster_key) : '';
    const badgeColor = it.source === 'douban' ? '#E86A0C' : (it.source === 'tmdb' ? '#3E9BD8' : '#8A94A6');
    return (
      <Pressable key={it.id} style={[st.card, glassLensStyle(t.dark)]}
        onPress={() => setDetail(it)}>
        {uri ? (
          <Image source={{uri}} style={st.poster} resizeMode="cover" />
        ) : (
          <View style={[st.poster, st.posterEmpty]}>
            <Text style={[st.posterEmptyTxt, {color: t.text}]} numberOfLines={3}>{it.title || '待确认'}</Text>
          </View>
        )}
        <View style={st.cardBadge}><Text style={[st.badgeTxt, {color: '#fff'}]}>{sourceBadge(it.source)}</Text></View>
        <Text style={[st.cardTitle, {color: t.text}]} numberOfLines={1}>{it.title}</Text>
        <Text style={[st.cardMeta, {color: t.muted}]} numberOfLines={1}>
          {[it.year, it.rate ? '★' + it.rate : ''].filter(Boolean).join(' · ') || '未匹配元数据'}
        </Text>
        {it.files && it.files.length > 1 ? (
          <Text style={[st.cardCount, {color: badgeColor}]}>{it.files.length} 个文件</Text>
        ) : null}
      </Pressable>
    );
  };

  return (
    <View style={[st.root, {backgroundColor: t.bg}]}>
      <LiquidBackdrop />
      <ScrollView
        style={{flex: 1}}
        contentContainerStyle={{paddingTop: 30, paddingHorizontal: 18, paddingBottom: 170}}
        showsVerticalScrollIndicator={false}
        keyboardShouldPersistTaps="handled">
        <View style={st.headRow}>
          <View>
            <Text style={[st.kicker, {color: '#E86A0C'}]}>MEDIA LIBRARY</Text>
            <Text style={[st.pageTitle, {color: t.text}]}>媒体库</Text>
          </View>
          <Btn title={scraping ? '刮削中…' : '✦ 刮削'} kind="primary" compact loading={scraping} onPress={doScrape} />
        </View>
        <Text style={[st.desc, {color: t.muted}]}>仅扫描本机 WebDAV /dav · 豆瓣优先 → TMDB 兜底 · 未匹配仍可直接播放。</Text>

        <View style={st.toolbar}>
          <Btn title="海报墙" kind={mode === 'wall' ? 'primary' : 'glass'} compact lite onPress={() => setMode('wall')} />
          <Btn title="文件浏览" kind={mode === 'files' ? 'primary' : 'glass'} compact lite onPress={() => setMode('files')} />
        </View>
        {msg ? <Text style={[st.meta, {color: '#E86A0C', marginBottom: 8}]}>{msg}</Text> : null}
        {remoteState ? (
          <Text style={[st.meta, {color: t.muted, marginBottom: 6}]}>
            进度已同步后端 · {remoteState.progress_count || 0} 条续播 / {remoteState.skip_count || 0} 条单片 F06
          </Text>
        ) : null}

        {mode === 'wall' ? (
          <View>
            <View style={st.toolbar}>
              {MEDIA_FILTERS.map(f => (
                <Pressable key={f.key} onPress={() => setFilter(f.key)}
                  style={[st.chip, glassLensStyle(t.dark), filter === f.key && {borderColor: '#E86A0C'}]}>
                  <Text style={[st.chipTxt, {color: filter === f.key ? '#E86A0C' : t.text}]}>{f.label}</Text>
                </Pressable>
              ))}
            </View>
            <View style={[st.searchPill, glassLensStyle(t.dark)]}>
              <TextInput value={q} onChangeText={setQ} placeholder="搜索片名 / 原文件名"
                placeholderTextColor={t.muted} style={[st.searchInput, {color: t.text}]} autoCorrect={false} />
            </View>

            {filter === 'all' && continuing.length > 0 ? (
              <View>
                <Text style={[st.section, {color: t.muted}]}>继续观看 · {continuing.length} 部</Text>
                <ScrollView horizontal showsHorizontalScrollIndicator={false} style={st.contRow}>
                  {continuing.map(it => (
                    <Pressable key={'c_' + it.id} style={[st.contCard, glassLensStyle(t.dark)]}
                      onPress={() => setDetail(it)}>
                      <Text style={[st.contTitle, {color: t.text}]} numberOfLines={1}>{it.title}</Text>
                      <Text style={[st.meta, {color: t.muted}]}>已看 {formatTime(it.progress || 0)}</Text>
                    </Pressable>
                  ))}
                </ScrollView>
              </View>
            ) : null}

            <Text style={[st.section, {color: t.muted}]}>
              {filter === 'unmatched' ? '待确认（未匹配）' : '全部媒体'} · {shown.length} 部
            </Text>
            {shown.length > 0 ? (
              <View style={st.grid}>
                {shown.map(renderCard)}
              </View>
            ) : (
              <Text style={[st.meta, {color: t.muted, marginVertical: 10}]}>
                {loading ? '正在读取媒体库索引…' : '暂无海报条目，点右上「✦ 刮削」开始匹配'}
              </Text>
            )}
          </View>
        ) : (
          <View>
            <View style={[st.pathBar, glassLensStyle(t.dark)]}>
              <Text style={[st.pathTxt, {color: t.text}]} numberOfLines={1}>📂 {normalizeMediaPath(path)}</Text>
            </View>
            <View style={st.toolbar}>
              <Btn title="上一级" kind="glass" compact lite disabled={path === '/'} onPress={() => setPath(parentMediaPath(path))} />
              <Btn title="刷新" kind="glass" compact lite loading={loading} onPress={() => load(path, recursive)} />
              <Btn title={'递归: ' + (recursive ? '开' : '关')} kind="default" compact lite onPress={() => setRecursive(!recursive)} />
            </View>
            <View style={[st.searchPill, glassLensStyle(t.dark)]}>
              <TextInput value={fileFilter} onChangeText={setFileFilter}
                placeholder="过滤当前列表文件名" placeholderTextColor={t.muted}
                style={[st.searchInput, {color: t.text}]} autoCorrect={false} />
            </View>
            <Text style={[st.meta, {color: t.muted, marginBottom: 10}]}>
              共 {files.length} 个视频 · {dirs.length} 个目录{recursive ? '（含子目录）' : ''}
            </Text>
            {dirs.length > 0 && !fileFilter.trim() ? (
              <View>
                <Text style={[st.section, {color: t.muted}]}>目录</Text>
                {dirs.map((d, i) => (
                  <Pressable key={'d_' + d.path + '_' + i} style={[st.row, glassLensStyle(t.dark)]}
                    onPress={() => { setFileFilter(''); setPath(d.path); }}>
                    <Text style={[st.ico, {color: '#E86A0C'}]}>◫</Text>
                    <Text style={[st.rowTitle, {color: t.text}]} numberOfLines={1}>{d.name}</Text>
                    <Text style={[st.rowMeta, {color: t.muted}]}>进入 ›</Text>
                  </Pressable>
                ))}
              </View>
            ) : null}
            <Text style={[st.section, {color: t.muted}]}>视频文件</Text>
            <FlatList data={shownFiles} keyExtractor={x => x.path} scrollEnabled={false}
              renderItem={({item}) => (
                <Pressable style={[st.row, glassLensStyle(t.dark)]} onPress={() => onPlay(item.path)}>
                  <Text style={[st.ico, {color: '#E86A0C'}]}>▶</Text>
                  <View style={{flex: 1, paddingRight: 8}}>
                    <Text style={[st.rowTitle, {color: t.text}]} numberOfLines={1}>{item.name}</Text>
                    <Text style={[st.rowMeta, {color: t.muted}]} numberOfLines={1}>
                      {joinMediaPath('/', item.path)} · {formatBytes(item.size)}
                    </Text>
                  </View>
                  <Text style={[st.rowMeta, {color: '#E86A0C'}]}>播放</Text>
                </Pressable>
              )}
            />
          </View>
        )}
        <Text style={[st.honest, {color: t.muted}]}>CloudSaver · 云盘刮削媒体库 · P2 海报墙</Text>
      </ScrollView>

      <MediaDetailSheet item={detail} onClose={() => setDetail(null)}
        onPlay={p => { setDetail(null); onPlay(p); }} />

      <Modal visible={!!scrapeRes} transparent animationType="fade">
        <View style={st.scrapeMask}>
          <View style={[st.scrapeBox, {backgroundColor: t.dark ? 'rgba(17,31,48,.97)' : 'rgba(255,255,255,.97)'}]}>
            <Text style={[st.scrapeTitle, {color: t.text}]}>✦ 刮削任务 · 豆瓣优先 → TMDB 兜底</Text>
            <Text style={[st.meta, {color: t.muted}]}>
              豆瓣 {scrapeRes?.douban || 0} · TMDB {scrapeRes?.tmdb || 0} · 待确认 {scrapeRes?.unmatched || 0}
            </Text>
            <ScrollView style={{maxHeight: 240}}>
              {(scrapeRes?.rows || []).map((r, i) => (
                <View key={i} style={[st.scrapeRow, glassLensStyle(t.dark)]}>
                  <View style={{flex: 1, paddingRight: 8}}>
                    <Text style={[st.scrapeName, {color: t.text}]} numberOfLines={1}>{r.title}</Text>
                    <Text style={[st.rowMeta, {color: t.muted}]} numberOfLines={1}>{r.file}</Text>
                  </View>
                  <Text style={[st.badgeTxt, {color: '#E86A0C'}]}>{r.source}</Text>
                </View>
              ))}
            </ScrollView>
            <Btn title="完成" kind="primary" compact onPress={() => setScrapeRes(null)} />
          </View>
        </View>
      </Modal>
    </View>
  );
}

const st = StyleSheet.create({
  root: {flex: 1, overflow: 'hidden'},
  headRow: {flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between'},
  kicker: {fontSize: 10, fontWeight: '800', letterSpacing: 1.8},
  pageTitle: {fontSize: 28, fontWeight: '900', letterSpacing: -0.8, marginTop: 2},
  desc: {fontSize: 12, lineHeight: 18, marginTop: 6, marginBottom: 10},
  toolbar: {flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginVertical: 10},
  chip: {paddingHorizontal: 11, paddingVertical: 7, borderRadius: 13},
  chipTxt: {fontSize: 11.5, fontWeight: '800'},
  searchPill: {flexDirection: 'row', alignItems: 'center', paddingHorizontal: 12, minHeight: 42, borderRadius: 16, marginBottom: 8},
  searchInput: {flex: 1, fontSize: 13, fontWeight: '600', padding: 0},
  pathBar: {paddingHorizontal: 14, paddingVertical: 10, marginTop: 12, borderRadius: 14},
  pathTxt: {fontSize: 13, fontWeight: '700'},
  section: {fontSize: 11, fontWeight: '800', marginTop: 12, marginBottom: 8, letterSpacing: 0.6},
  grid: {flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between'},
  card: {width: '47%', padding: 8, marginBottom: 10, borderRadius: 16},
  poster: {width: '100%', height: 142, borderRadius: 11},
  posterEmpty: {alignItems: 'center', justifyContent: 'center', padding: 10,
    backgroundColor: 'rgba(120,150,190,.22)'},
  posterEmptyTxt: {fontSize: 14, fontWeight: '800', textAlign: 'center'},
  cardBadge: {position: 'absolute', top: 14, left: 14, backgroundColor: 'rgba(15,28,44,.78)',
    borderRadius: 8, paddingHorizontal: 6, paddingVertical: 2},
  badgeTxt: {fontSize: 10, fontWeight: '800'},
  cardTitle: {fontSize: 13, fontWeight: '800', marginTop: 7},
  cardMeta: {fontSize: 10.5, marginTop: 2},
  cardCount: {fontSize: 10, fontWeight: '800', marginTop: 2},
  contRow: {marginBottom: 6},
  contCard: {paddingHorizontal: 12, paddingVertical: 9, borderRadius: 13, marginRight: 8, minWidth: 120},
  contTitle: {fontSize: 12, fontWeight: '800'},
  row: {flexDirection: 'row', alignItems: 'center', padding: 11, marginBottom: 8, borderRadius: 16},
  ico: {fontSize: 16, marginRight: 10},
  rowTitle: {fontSize: 13, fontWeight: '800', lineHeight: 18, flex: 1},
  rowMeta: {fontSize: 10.5, marginTop: 2},
  meta: {fontSize: 11, lineHeight: 16},
  scrapeMask: {flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: 'rgba(4,12,24,.58)', padding: 20},
  scrapeBox: {width: '100%', borderRadius: 20, padding: 16},
  scrapeTitle: {fontSize: 15, fontWeight: '900', marginBottom: 6},
  scrapeRow: {flexDirection: 'row', alignItems: 'center', padding: 9, marginBottom: 6, borderRadius: 12},
  scrapeName: {fontSize: 12, fontWeight: '800'},
  honest: {fontSize: 10, lineHeight: 15, marginTop: 18, opacity: 0.75},
});
