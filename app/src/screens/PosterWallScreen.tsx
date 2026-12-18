import React, {useState} from 'react';
import {View, Text, StyleSheet, Image, Linking, TouchableOpacity} from 'react-native';
import {useNavigation} from '@react-navigation/native';
import {api} from '../api';
import {useTheme} from '../ThemeContext';
import {tick} from '../haptics';
import {Screen, Card, SectionTitle, PanelHead, Field, Btn, ToastBridge, Segmented, FilterChip} from '../components';

interface PosterItem {
  title: string; year: string; poster: string; poster_url: string;
  id: string; source: string; rate: string;
}

export default function PosterWallScreen({embedded = false}: {embedded?: boolean}) {
  const {theme: t} = useTheme();
  const navigation = useNavigation();
  const [keyword, setKeyword] = useState('');
  const [items, setItems] = useState<PosterItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [tone, setTone] = useState<'info' | 'ok' | 'err'>('info');
  const [busyKey, setBusyKey] = useState('');
  const [source, setSource] = useState<'search' | 'wish' | 'daily'>('search');
  const [dailyTag, setDailyTag] = useState('热门');

  const loadWish = async () => {
    setBusy(true); setMsg(''); setItems([]);
    try {
      const d = await api.getDoubanWish(30);
      setItems(d.items || []);
      if (!(d.items || []).length) { setMsg('想看清单为空，请先在设置 → 媒体源添加豆瓣用户ID'); setTone('info'); }
      else if (d.errors && Object.keys(d.errors).length) { setMsg('部分用户抓取失败（已显示成功项）'); setTone('info'); }
    } catch (e: any) { setMsg(e.message || String(e)); setTone('err'); }
    finally { setBusy(false); }
  };

  const loadDaily = async (tag = dailyTag) => {
    setBusy(true); setMsg(''); setItems([]);
    try {
      const d = await api.getDoubanDaily(tag, 30);
      setItems(d.items || []);
      if (!(d.items || []).length) { setMsg('榜单暂时为空，换个分类或稍后重试'); setTone('info'); }
    } catch (e: any) { setMsg(e.message || String(e)); setTone('err'); }
    finally { setBusy(false); }
  };

  const search = async () => {
    const kw = keyword.trim();
    if (!kw) { setMsg('先输入片名'); setTone('err'); return; }
    setBusy(true); setMsg(''); setItems([]);
    try {
      const d = await api.getPosterWall(kw);
      setItems(d.items || []);
      if (!(d.items || []).length) { setMsg('没拿到海报，检查媒体源配置或使用更常见的片名'); setTone('info'); }
      else if (d.errors && Object.keys(d.errors).length) {
        setMsg('部分源不可用（已在结果中标出可用项）'); setTone('info');
      }
    } catch (e: any) { setMsg(e.message || String(e)); setTone('err'); }
    finally { setBusy(false); }
  };

  const save = async (item: PosterItem) => {
    if (busyKey) return;
    setBusyKey('s' + item.id);
    setMsg('正在用片名搜资源并转存…'); setTone('info');
    try {
      const d = await api.post('/api/save', {keyword: item.title, index: 1});
      setMsg(d.message || '已加入转存'); setTone('ok');
    } catch (e: any) { setMsg(e.message || String(e)); setTone('err'); }
    finally { setBusyKey(''); }
  };

  const watch = async (item: PosterItem) => {
    if (busyKey) return;
    setBusyKey('w' + item.id);
    setMsg('正在加入追更…'); setTone('info');
    try {
      await api.post('/api/watch', {keyword: item.title});
      setMsg('已加入追更：' + item.title); setTone('ok');
    } catch (e: any) { setMsg(e.message || String(e)); setTone('err'); }
    finally { setBusyKey(''); }
  };

  const rateTier = (rate: string): {label: string; color: string} | null => {
    const v = parseFloat(rate);
    if (isNaN(v)) return null;
    if (v >= 9) return {label: '神作', color: t.gold};
    if (v >= 8) return {label: '口碑极佳', color: t.accent};
    if (v >= 7) return {label: '高分推荐', color: t.ok};
    if (v >= 6) return {label: '整体稳定', color: t.textDim};
    return {label: '分数偏低', color: t.muted};
  };

  const openDetail = (item: PosterItem) => {
    if (item.source === 'tmdb' || !/^\d+$/.test(String(item.id || ''))) {
      setMsg('该海报源暂无豆瓣详情页'); setTone('info'); return;
    }
    Linking.openURL(`https://movie.douban.com/subject/${item.id}/`).catch(() => {
      setMsg('无法打开豆瓣详情页'); setTone('err');
    });
  };

  const searchResources = async (item: PosterItem) => {
    if (busyKey) return;
    setBusyKey('r' + item.id); setMsg('正在搜资源…'); setTone('info');
    try {
      const d = await api.post('/api/search', {keyword: item.title});
      setBusyKey('');
      if (!d.results?.length) { setMsg('暂无资源：' + item.title); setTone('info'); return; }
      (navigation as any).navigate('Hero', {data: d, keyword: item.title});
    } catch (e: any) { setMsg(e.message || String(e)); setTone('err'); setBusyKey(''); }
  };

  const cols: PosterItem[][] = [];
  items.forEach((it, i) => { (cols[i % 2] || (cols[i % 2] = [])).push(it); });

  return (
    <Screen title="海报墙" embedded={embedded}>
      <PanelHead eyebrow="Poster Wall" title="海报墙"
        desc="豆瓣 / TMDB 高清海报，点保存转存到网盘，点追更加入监控。" />
      <Segmented items={[{key: 'search', label: '片名搜索'}, {key: 'wish', label: '我的想看'}, {key: 'daily', label: '每日推荐'}]}
        value={source} onChange={k => {
          const next = k as 'search' | 'wish' | 'daily';
          setSource(next); setItems([]); setMsg('');
          if (next === 'wish') loadWish();
          if (next === 'daily') loadDaily(dailyTag);
        }} />
      {source === 'search' ? (
        <View style={{flexDirection: 'row', alignItems: 'flex-end', marginTop: 8}}>
          <View style={{flex: 1}}><Field label="片名" value={keyword} onChange={setKeyword} placeholder="输入片名搜海报" /></View>
          <View style={{marginLeft: 8, marginBottom: 2}}><Btn title={busy ? '搜集中…' : '搜海报'} kind="primary" loading={busy} onPress={search} /></View>
        </View>
      ) : source === 'daily' ? (
        <View style={{flexDirection: 'row', flexWrap: 'wrap', marginTop: 8}}>
          {['热门', '最新', '经典', '冷门佳片'].map(tg => (
            <View key={tg} style={{marginRight: 6, marginBottom: 6}}>
              <FilterChip label={tg} active={dailyTag === tg} onPress={() => { setDailyTag(tg); loadDaily(tg); }} />
            </View>
          ))}
        </View>
      ) : (
        <View style={{marginTop: 8}}>
          <Btn title={busy ? '加载中…' : '刷新想看清单'} kind="glass" loading={busy} onPress={loadWish} />
        </View>
      )}

      {items.length ? (
        <>
          <SectionTitle>{source === 'wish' ? '想看清单' : source === 'daily' ? `每日推荐 · ${dailyTag}` : '海报结果'} · {items.length} 部</SectionTitle>
          <View style={{flexDirection: 'row', alignItems: 'flex-start'}}>
            {cols.map((col, ci) => (
              <View key={ci} style={{flex: 1, marginRight: ci === 0 ? 6 : 0}}>
                {col.map((it, i) => (
                  <View key={it.source + it.id + i} style={{marginBottom: 12}}>
                    <Card>
                      <View style={{padding: 8}}>
                        <TouchableOpacity onPressIn={() => tick(8)} onPress={() => searchResources(it)} activeOpacity={0.8}>
                          {it.poster_url ? (
                            <Image source={{uri: api.mediaUrl(it.poster_url)}} style={s.poster} resizeMode="cover" />
                          ) : <View style={[s.poster, {backgroundColor: '#1A1A1A'}]} />}
                        </TouchableOpacity>
                        <TouchableOpacity onPressIn={() => tick(8)} onPress={() => openDetail(it)} activeOpacity={0.7}>
                          <Text style={{color: t.text, fontSize: 13, fontWeight: '700', marginTop: 6, height: 36, lineHeight: 18}} numberOfLines={2}>{it.title}</Text>
                        </TouchableOpacity>
                        <View style={{flexDirection: 'row', alignItems: 'center', marginTop: 2, height: 16}}>
                          {(() => { const tier = rateTier(it.rate); return tier ? (
                            <Text numberOfLines={1} style={{color: tier.color, fontSize: 10, fontWeight: '700', marginRight: 6}}>
                              {tier.label} {it.rate}
                            </Text>
                          ) : null; })()}
                          <Text numberOfLines={1} style={{color: t.muted, fontSize: 11, flexShrink: 1}}>
                            {[it.year, it.source === 'tmdb' ? 'TMDB' : '豆瓣'].filter(Boolean).join(' · ')}
                          </Text>
                        </View>
                        <View style={{flexDirection: 'row', marginTop: 6}}>
                          <View style={{flex: 1, marginRight: 4}}>
                            <Btn title="保存" kind="primary" onPress={() => save(it)} disabled={!!busyKey} />
                          </View>
                          <View style={{flex: 1}}>
                            <Btn title="追更" kind="glass" onPress={() => watch(it)} disabled={!!busyKey} />
                          </View>
                        </View>
                      </View>
                    </Card>
                  </View>
                ))}
              </View>
            ))}
          </View>
        </>
      ) : null}
      <ToastBridge text={msg} tone={tone} />
    </Screen>
  );
}

const s = StyleSheet.create({
  poster: {width: '100%', height: 150, borderRadius: 8},
});
