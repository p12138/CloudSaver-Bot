import React, {useState} from 'react';
import {View, Text, StyleSheet, Image} from 'react-native';
import {api} from '../api';
import {useNavigation} from '@react-navigation/native';
import {useTheme} from '../ThemeContext';
import {Screen, Card, SectionTitle, PanelHead, SearchExpand, LoadDone, CartButton, SourceBadge, FeatureCard, FilterChip, ToastBridge} from '../components';

interface Result { index: number; title: string; url: string; size?: string; quality?: string; validity?: string; checked_at?: number; }

export default function SearchScreen({embedded = false}: {embedded?: boolean}) {
  const {theme: t} = useTheme();
  const navigation = useNavigation();
  const [keyword, setKeyword] = useState('');
  const [data, setData] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [tone, setTone] = useState<'info' | 'ok' | 'err'>('info');
  const [saved, setSaved] = useState<{[k: number]: boolean}>({});
  const [saving, setSaving] = useState<number | null>(null);
  const [sort, setSort] = useState<'default' | 'quality' | 'size'>('default');

  const doSearch = async (q?: string) => {
    const kw = (q !== undefined ? q : keyword).trim();
    setMsg(''); setData(null); setSaved({});
    if (!kw) { setMsg('先输入片名'); setTone('err'); return; }
    if (q !== undefined) setKeyword(q);
    setBusy(true);
    try {
      const d = await api.post('/api/search', {keyword: kw});
      setData(d);
      if (!d.results?.length) { setMsg('没搜到资源'); setTone('info'); }
    } catch (e: any) { setMsg(e.message || String(e)); setTone('err'); }
    finally { setBusy(false); }
  };

  const save = async (index: number) => {
    if (saving !== null) return;
    setSaving(index); setMsg('正在转存…'); setTone('info');
    try {
      const d = await api.post('/api/save', {keyword: keyword.trim(), index});
      setSaved(prev => ({...prev, [index]: true}));
      setMsg(d.message || '已保存'); setTone('ok');
    } catch (e: any) { setMsg(e.message || String(e)); setTone('err'); }
    finally { setSaving(null); }
  };

  const poster = data?.poster_url ? api.mediaUrl(data.poster_url) : '';
  const ordered = (() => {
    let arr = [...(data?.results || [])];
    if (sort === 'quality') arr.sort((a: any, b: any) => String(b.quality || '').localeCompare(String(a.quality || '')));
    if (sort === 'size') arr.sort((a: any, b: any) => (parseFloat(b.size) || 0) - (parseFloat(a.size) || 0));
    return arr;
  })();

  return (
    <Screen title="搜索转存" embedded={embedded}>
      <PanelHead eyebrow="Search & Save" title="搜索转存"
        desc="搜片、选源、一键转存到夸克网盘。所有操作真实生效。" />

      <View style={s.statRow}>
        <View style={s.statCell}><FeatureCard icon="⌕" title="全网搜索" desc="多源聚合检索" tone="accent" /></View>
        <View style={s.statCell}><FeatureCard icon="⇩" title="一键转存" desc="云端沉淀保存" tone="gold" /></View>
      </View>

      <SectionTitle>搜索 · 图标平滑展开为输入框</SectionTitle>
      <View style={s.searchWrap}>
        <SearchExpand placeholder="输入片名，回车或点图标搜索" onSubmit={doSearch} busy={busy} />
      </View>

      {/* 加载→完成过渡：常驻组件，靠 running 驱动，保证最小展示时长 */}
      <LoadDone running={busy} duration={1200} minShow={900} doneHold={700} doneText="检索完成" />

      {data ? (
        <Card glow onPress={() => (navigation as any).navigate('Hero', {data, keyword})}>
          <View style={s.posterRow}>
            {poster ? <Image source={{uri: poster}} style={s.poster} /> : null}
            <View style={s.meta}>
              <Text style={[s.title, {color: t.text}]}>{data.movie?.title || data.title || keyword}</Text>
              <Text style={[s.sub, {color: t.muted}]}>
                {[data.movie?.year, data.movie?.rate ? `★ ${data.movie.rate}` : '',
                  ...(Array.isArray(data.movie?.types) ? data.movie.types : [])].filter(Boolean).join(' · ') || '点按查看影视详情 →'}
              </Text>
            </View>
          </View>
        </Card>
      ) : null}

      {data?.results?.length ? <SectionTitle>结果 · 点按转存</SectionTitle> : null}
      {data?.results?.length ? (
        <View style={s.filterRow}>
          <FilterChip label="默认" active={sort === 'default'} onPress={() => setSort('default')} />
          <FilterChip label="按质量" active={sort === 'quality'} onPress={() => setSort('quality')} />
          <FilterChip label="按大小" active={sort === 'size'} onPress={() => setSort('size')} />
        </View>
      ) : null}
      {ordered.map((r: Result) => (
        <View key={r.index} style={[s.item, {borderColor: t.glassBorder, backgroundColor: t.panel}]}>
          <SourceBadge text={String(r.index)} />
          <View style={s.itemBody}>
            <Text style={[s.itemTitle, {color: t.text}]} numberOfLines={2}>{r.title}</Text>
            <Text style={[s.itemMeta, {color: t.muted}]}>
              {[r.quality, r.size].filter(Boolean).join(' · ')}
              {r.validity ? ` · ${r.validity === '有效' ? '✓ 链接有效' : r.validity === '失效' ? '✗ 链接失效' : '? 未检测'}` : ''}
            </Text>
          </View>
          <CartButton compact added={!!saved[r.index]} busy={saving === r.index} onAdd={() => save(r.index)} />
        </View>
      ))}

      <ToastBridge text={msg} tone={tone} />
    </Screen>
  );
}

const s = StyleSheet.create({
  statRow: {flexDirection: 'row'},
  statCell: {flex: 1, marginRight: 8},
  searchWrap: {marginBottom: 8},
  filterRow: {flexDirection: 'row', flexWrap: 'wrap', marginBottom: 8},
  posterRow: {flexDirection: 'row', alignItems: 'flex-start'},
  poster: {width: 84, height: 116, borderRadius: 8, backgroundColor: '#222'},
  meta: {marginLeft: 12, flex: 1},
  title: {fontSize: 17, fontWeight: '700', marginBottom: 6},
  sub: {fontSize: 13},
  item: {flexDirection: 'row', alignItems: 'center', borderWidth: 1, borderRadius: 12,
    padding: 10, marginBottom: 8},
  badge: {width: 28, height: 28, borderRadius: 6, alignItems: 'center', justifyContent: 'center'},
  badgeText: {fontWeight: '800', fontSize: 14},
  itemBody: {flex: 1, marginHorizontal: 10},
  itemTitle: {fontSize: 14},
  itemMeta: {fontSize: 12, marginTop: 3},
});
