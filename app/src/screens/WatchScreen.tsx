import React, {useEffect, useRef, useState} from 'react';
import {View, Text, StyleSheet, Alert, TouchableOpacity} from 'react-native';
import DraggableFlatList, {ScaleDecorator, RenderItemParams} from 'react-native-draggable-flatlist';
import {api} from '../api';
import {useTheme} from '../ThemeContext';
import {tick} from '../haptics';
import {Screen, Card, Btn, Field, Row, PanelHead, Toggle, StatCard, SectionTitle, HeatGrid, CompactSheet, ToastBridge, EmptyState, Skeleton} from '../components';

interface WatchItem {
  keyword: string; save_path: string; source: string; max_new_per_run: number;
  enabled: boolean; mode: string; share_url: string;
}

export default function WatchScreen({embedded = false, active = true}: {embedded?: boolean; active?: boolean}) {
  const {theme: t} = useTheme();
  const [items, setItems] = useState<WatchItem[]>([]);
  const [stats, setStats] = useState<any>({});
  const [adding, setAdding] = useState(false);
  const [kw, setKw] = useState('');
  const [path, setPath] = useState('');
  const [maxN, setMaxN] = useState('3');
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  // 静默刷新时数据没变就不 setState，避免隐藏页恢复显示时无谓重渲染卡一下
  const load = (silent = false) => api.get('/api/watch').then((d: any) => {
    const next = d.items || [];
    const nextStats = d.stats || {};
    setItems((prev: WatchItem[]) => (JSON.stringify(prev) === JSON.stringify(next) ? prev : next));
    setStats((prev: any) => (JSON.stringify(prev) === JSON.stringify(nextStats) ? prev : nextStats));
    if (!silent) setLoading(false);
  }).catch((e: any) => { if (!silent) { setMsg(e.message || String(e)); setLoading(false); } });
  const firstLoad = useRef(false);
  useEffect(() => {
    if (!firstLoad.current) { firstLoad.current = true; load(); return; }
    if (active) load(true); // 从其它子页切回追更：后台静默刷新，不闪骨架屏
  }, [active]);

  const add = async () => {
    if (!kw.trim()) { setMsg('关键词不能为空'); return; }
    setBusy(true);
    try {
      await api.post('/api/watch', {
        keyword: kw.trim(), save_path: path.trim(), source: 'auto',
        max_new_per_run: Math.max(1, Number(maxN) || 3), enabled: true, mode: 'keyword',
      });
      setKw(''); setPath(''); setAdding(false); setMsg('已添加'); load();
    } catch (e: any) { setMsg(e.message || String(e)); }
    finally { setBusy(false); }
  };

  const run = async (keyword: string) => {
    setMsg(`正在追更「${keyword}」…`);
    try {
      const d = await api.post(`/api/watch/${encodeURIComponent(keyword)}/run`);
      setMsg(d.note || (d.ok ? '追更完成' : '追更失败'));
    } catch (e: any) { setMsg(e.message || String(e)); }
  };

  const remove = (keyword: string) => {
    Alert.alert('删除追更', `确定删除「${keyword}」？`, [
      {text: '取消', style: 'cancel'},
      {text: '删除', style: 'destructive', onPress: async () => {
        try { await api.del(`/api/watch/${encodeURIComponent(keyword)}`); setMsg('已删除'); load(); }
        catch (e: any) { setMsg(e.message || String(e)); }
      }},
    ]);
  };

  const toggleItem = async (item: WatchItem) => {
    try {
      await api.post('/api/watch', {
        keyword: item.keyword, save_path: item.save_path, source: item.source || 'auto',
        max_new_per_run: item.max_new_per_run, enabled: !item.enabled, mode: item.mode,
      });
      setMsg(item.enabled ? '已停用' : '已启用'); load();
    } catch (e: any) { setMsg(e.message || String(e)); }
  };

  /** 拖拽结束：库已给出排好序的新数组，即时更新 + 持久化；失败回滚 */
  const commitOrder = async (next: WatchItem[]) => {
    const prev = items;
    setItems(next);
    try {
      await api.post('/api/watch/reorder', {keywords: next.map((i: WatchItem) => i.keyword)});
      setMsg('顺序已保存');
    } catch (e: any) {
      setItems(prev);
      setMsg(e.message || '排序保存失败');
    }
  };

  /** 单条追更卡片：长按手柄触发 drag，ScaleDecorator 提供浮起/让位动画 */
  const renderItem = ({item, drag, isActive}: RenderItemParams<WatchItem>) => {
    const st = stats[item.keyword];
    return (
      <ScaleDecorator>
        <View style={[
          s.itemWrap,
          isActive && {
            zIndex: 20,
            elevation: 0,
            shadowColor: t.accent,
            shadowOpacity: 0.32,
            shadowRadius: 24,
            shadowOffset: {width: 0, height: 12},
          },
        ]}>
          <TouchableOpacity
            activeOpacity={0.7}
            onLongPress={() => { tick(10); drag(); }}
            disabled={isActive}
            accessibilityRole="button"
            accessibilityLabel="按住拖动排序"
            style={[s.dragHandle, isActive && {backgroundColor: t.accent, opacity: 0.9}]}>
            <Text style={[s.dragHandleText, isActive && {color: t.onAccent}]}>{isActive ? '⠿ 拖动中 · 松手保存顺序' : `⠿ 按住拖动 · ${item.keyword}`}</Text>
          </TouchableOpacity>
          <View style={isActive && {borderColor: t.accent}}>
            <Card>
            <View style={s.cardHead}>
              <Text style={[s.kw, {color: t.text}]}>🔖 {item.keyword}</Text>
              <View style={[s.pill, {backgroundColor: item.enabled ? t.accent : t.ghost}]}>
                <Text style={[s.pillText, {color: item.enabled ? t.onAccent : t.muted}]}>
                  {item.enabled ? '监控中' : '已停用'}
                </Text>
              </View>
            </View>
            <Row label="模式" value={item.mode === 'share' ? '分享链接' : '关键词'} />
            <Row label="保存目录" value={item.save_path || '/'} />
            <Row label="每轮上限" value={String(item.max_new_per_run)} />
            {st ? <Row label="快照" value={`新增 ${st.new ?? 0} / 共 ${st.total ?? 0}`} /> : null}
            <View style={s.divider} />
            <Toggle label="启用规则" value={item.enabled} onChange={() => toggleItem(item)} />
            <View style={s.btnRow}>
              <Btn title="立即追更" kind="primary" onPress={() => run(item.keyword)} />
              <Btn title="删除" kind="danger" onPress={() => remove(item.keyword)} />
            </View>
            </Card>
          </View>
        </View>
      </ScaleDecorator>
    );
  };

  /** 列表头部：统计 + 热力图 + 新增按钮（随列表一起滚动，无嵌套 ScrollView） */
  const listHeader = (
    <View>
      <PanelHead eyebrow="Watchlist" title="追更"
        desc="定时探测更新，自动把新集转存到云端。" />
      <View style={s.statRow}>
        <View style={s.statCell}><StatCard label="监控规则" sub="条在追踪" value={String(items.length)} tone="accent" /></View>
        <View style={s.statCell}><StatCard label="启用中" sub="条运行中" value={String(items.filter(i => i.enabled).length)} tone="ok" /></View>
      </View>
      <SectionTitle>追更分布 · 各规则累计集数</SectionTitle>
      {items.length ? (
        <HeatGrid
          values={items.map(i => Number(stats[i.keyword]?.total || 0))}
          labels={items.map(i => i.keyword.slice(0, 2))}
        />
      ) : (
        <EmptyState icon="▤" title="暂无分布数据" desc="添加追更规则后，这里显示各规则的累计集数分布。" compact />
      )}
      <Btn title={adding ? '取消' : '＋ 新增追更'} kind={adding ? 'default' : 'primary'} onPress={() => setAdding(v => !v)} />
    </View>
  );

  return (
    <Screen title="追更" embedded={embedded} scroll={false}>
      <CompactSheet visible={adding} title="新增追更规则" onClose={() => setAdding(false)}>
        <Field label="关键词" value={kw} onChange={setKw} placeholder="要追的片名/关键词" />
        <Field label="保存目录" value={path} onChange={setPath} placeholder="/来自：分享/影视" />
        <Field label="每轮最多转存" value={maxN} onChange={setMaxN} placeholder="3" />
        <Btn title="添加" kind="primary" onPress={add} loading={busy} />
      </CompactSheet>

      {loading ? (
        <View style={s.listPad}><Skeleton rows={3} /></View>
      ) : items.length === 0 && !adding ? (
        <View style={s.listPad}><EmptyState icon="▤" title="还没有追更项" desc="点「新增追更」开始监控片名更新。" compact /></View>
      ) : (
        <DraggableFlatList
          data={items}
          keyExtractor={(item: WatchItem) => item.keyword}
          renderItem={renderItem}
          onDragEnd={({data}: {data: WatchItem[]}) => commitOrder(data)}
          ListHeaderComponent={listHeader}
          contentContainerStyle={s.listPad}
          activationDistance={12}
        />
      )}

      <ToastBridge text={msg} />
    </Screen>
  );
}

const s = StyleSheet.create({
  listPad: {padding: 14, paddingBottom: 72},
  itemWrap: {marginBottom: 12},
  statRow: {flexDirection: 'row'}, statCell: {flex: 1, marginRight: 8},
  cardHead: {flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6},
  kw: {fontSize: 16, fontWeight: '700', flex: 1},
  pill: {paddingHorizontal: 10, paddingVertical: 4, borderRadius: 12},
  pillText: {fontSize: 11, fontWeight: '700'},
  divider: {height: 1, backgroundColor: 'rgba(128,128,128,.15)', marginVertical: 8},
  btnRow: {gap: 28, flexDirection: 'row', flexWrap: 'wrap', marginTop: 20, marginBottom: 20},
  dragHandle: {flexDirection: 'row', alignItems: 'center', justifyContent: 'center', paddingVertical: 8, marginBottom: 6, borderRadius: 8, backgroundColor: 'rgba(128,128,128,.12)'},
  dragHandleText: {fontSize: 12, fontWeight: '600', color: 'rgba(128,128,128,.9)'},
});
