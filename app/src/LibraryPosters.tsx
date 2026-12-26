// LibraryPosters.tsx —— 片库内嵌海报列表（我的想看 / 每日推荐）
// 修复「海报加载一直闪动」：去掉每 50ms setState + 原生 blurRadius 重算（Android 动态 blurRadius 会重绘闪屏），
// 改为纯 GPU 驱动的 700ms 一次动画：透明度 0.25→1 + 缩放 1.04→1 + 柔雾层 opacity 0.45→0，全程无 setState 重渲染。
import React, {useEffect, useRef, useState} from 'react';
import {View, Text, StyleSheet, Image, Linking, TouchableOpacity, Animated, Easing} from 'react-native';
import {useNavigation} from '@react-navigation/native';
import {api} from './api';
import {useTheme} from './ThemeContext';
import {tick} from './haptics';
import {Btn, ToastBridge} from './components';
import ActionProgressButton from './ActionProgressButton';
import {glassLensStyle} from './GlassBottomBar';

interface PosterItem {
  title: string; year: string; poster: string; poster_url: string;
  id: string; source: string; rate: string;
}

const TAGS = ['热门', '最新', '经典', '冷门佳片'];

export default function LibraryPosters({mode, activeTag, onTagChange}: {
  mode: 'wish' | 'daily'; activeTag: string; onTagChange: (tag: string) => void;
}) {
  const {theme: t} = useTheme();
  const navigation = useNavigation();
  const [items, setItems] = useState<PosterItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [tone, setTone] = useState<'info' | 'ok' | 'err'>('info');
  const [busyKey, setBusyKey] = useState('');

  // 用 batch state 一次性提交 items + busy，避免多次渲染跳动
  const reveal = useRef(new Animated.Value(1)).current;
  const reqGen = useRef(0);

  const showItems = (list: PosterItem[]) => {
    reveal.stopAnimation();
    setItems(list);
    reveal.setValue(0);
    Animated.timing(reveal, {toValue: 1, duration: 700, easing: Easing.out(Easing.cubic), useNativeDriver: true}).start();
  };

  const loadWish = async () => {
    const gen = ++reqGen.current;
    setBusy(true); setMsg(''); setItems([]);
    try {
      const d = await api.getDoubanWish(30);
      if (gen !== reqGen.current) return;
      showItems(d.items || []);
      if (!(d.items || []).length) { setMsg('想看清单为空，可在完整设置 → 媒体源里添加豆瓣想看用户ID'); setTone('info'); }
      else if (d.errors && Object.keys(d.errors).length) { setMsg('部分用户抓取失败（已显示成功项）'); setTone('info'); }
    } catch (e: any) { if (gen === reqGen.current) { setMsg(e.message || String(e)); setTone('err'); } }
    finally { if (gen === reqGen.current) setBusy(false); }
  };

  const loadDaily = async (tag: string) => {
    const gen = ++reqGen.current;
    setBusy(true); setMsg(''); setItems([]);
    try {
      const d = await api.getDoubanDaily(tag, 30);
      if (gen !== reqGen.current) return;
      showItems(d.items || []);
      if (!(d.items || []).length) { setMsg('榜单暂时为空，换个分类或稍后重试'); setTone('info'); }
    } catch (e: any) { if (gen === reqGen.current) { setMsg(e.message || String(e)); setTone('err'); } }
    finally { if (gen === reqGen.current) setBusy(false); }
  };

  useEffect(() => {
    if (mode === 'wish') loadWish();
    else loadDaily(activeTag);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode]);

  const save = async (item: PosterItem) => {
    if (busyKey) { setMsg('还有操作正在进行，请稍候'); setTone('info'); throw new Error('busy'); }
    setBusyKey('s' + item.id);
    setMsg('正在用片名搜资源并转存…'); setTone('info');
    try {
      const d = await api.post('/api/save', {keyword: item.title, index: 1});
      setMsg(d.message || '已加入转存'); setTone('ok');
      return d;
    } catch (e: any) { setMsg(e.message || String(e)); setTone('err'); throw e; }
    finally { setBusyKey(''); }
  };

  const watch = async (item: PosterItem) => {
    if (busyKey) { setMsg('还有操作正在进行，请稍候'); setTone('info'); throw new Error('busy'); }
    setBusyKey('w' + item.id);
    setMsg('正在加入追更…'); setTone('info');
    try {
      const d = await api.post('/api/watch', {keyword: item.title});
      setMsg('已加入追更：' + item.title); setTone('ok');
      return d;
    } catch (e: any) { setMsg(e.message || String(e)); setTone('err'); throw e; }
    finally { setBusyKey(''); }
  };

  const rateTier = (rate: string): {label: string; color: string} | null => {
    const v = parseFloat(rate);
    if (isNaN(v)) return null;
    if (v >= 9) return {label: '神作', color: t.gold};
    if (v >= 8) return {label: '口碑极佳', color: '#E86A0C'};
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
    <View>
      {mode === 'daily' ? (
        <View style={s.tagRow}>
          {TAGS.map(tg => (
            <Btn key={tg} compact title={activeTag === tg ? `${tg} ✓` : tg} kind="glass" onPress={() => { onTagChange(tg); loadDaily(tg); }} />
          ))}
        </View>
      ) : (
        <View style={s.refreshRow}>
          <Btn compact title={busy ? '加载中…' : '刷新想看清单'} kind="glass" loading={busy} onPress={loadWish} />
        </View>
      )}

      {items.length ? (
        <Animated.View style={{
          opacity: reveal.interpolate({inputRange: [0, 1], outputRange: [0.25, 1]}),
          transform: [{scale: reveal.interpolate({inputRange: [0, 1], outputRange: [1.04, 1]})}],
        }}>
          <View style={s.gridWrap}>
            {cols.map((col, ci) => (
              <View key={ci} style={[s.col, ci === 0 && {marginRight: 8}]}>
                {col.map((it, i) => (
                  <View key={it.source + '-' + it.id + '-' + i} style={[s.pCard, glassLensStyle(t.dark)]}>
                    <TouchableOpacity onPressIn={() => tick(8)} onPress={() => searchResources(it)} activeOpacity={0.85}>
                      {it.poster_url ? (
                        <Image source={{uri: api.mediaUrl(it.poster_url)}} style={s.poster} resizeMode="cover" />
                      ) : <View style={[s.poster, {backgroundColor: '#22384E'}]} />}
                    </TouchableOpacity>
                    <TouchableOpacity onPressIn={() => tick(8)} onPress={() => openDetail(it)} activeOpacity={0.7}>
                      <Text style={{color: t.text, fontSize: 12.5, fontWeight: '700', marginTop: 6, height: 34, lineHeight: 17}} numberOfLines={2}>{it.title}</Text>
                    </TouchableOpacity>
                    <View style={s.rateRow}>
                      {(() => { const tier = rateTier(it.rate); return tier ? (
                        <Text numberOfLines={1} style={{color: tier.color, fontSize: 10, fontWeight: '700', marginRight: 4}}>{tier.label} {it.rate}</Text>
                      ) : null; })()}
                      <Text numberOfLines={1} style={{color: t.muted, fontSize: 10, flexShrink: 1}}>
                        {[it.year, it.source === 'tmdb' ? 'TMDB' : '豆瓣'].filter(Boolean).join(' · ')}
                      </Text>
                    </View>
                    <View style={s.btnRow}>
                      <View style={{flex: 1, marginRight: 4}}><ActionProgressButton compact title="保存" task={() => save(it)} /></View>
                      <View style={{flex: 1}}><ActionProgressButton compact title="追更" task={() => watch(it)} /></View>
                    </View>
                  </View>
                ))}
              </View>
            ))}
          </View>
          {/* 柔雾渐隐层（GPU opacity 0.5→0，代替生硬 blurRadius 跳动，绝无闪烁） */}
          <Animated.View pointerEvents="none" style={[StyleSheet.absoluteFill, {
            borderRadius: 20,
            backgroundColor: t.dark ? 'rgba(12,24,36,.85)' : 'rgba(255,255,255,.85)',
            opacity: reveal.interpolate({inputRange: [0, 1], outputRange: [0.55, 0]}),
          }]} />
        </Animated.View>
      ) : busy ? <PosterSkeleton /> : null}

      <ToastBridge text={msg} tone={tone} />
    </View>
  );
}

function PosterSkeleton() {
  const {theme: t} = useTheme();
  const sweep = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    const a = Animated.loop(Animated.timing(sweep, {toValue: 1, duration: 950, easing: Easing.inOut(Easing.quad), useNativeDriver: true}));
    sweep.setValue(0);
    a.start();
    return () => { a.stop(); sweep.stopAnimation(); };
  }, [sweep]);
  return (
    <View style={{flexDirection: 'row', flexWrap: 'wrap', marginTop: 8, marginHorizontal: -4}}>
      {[0, 1, 2, 3].map(i => (
        <View key={i} style={{width: '50%', padding: 4}}>
          <View style={[s.skCard, {borderColor: t.glassBorder, backgroundColor: t.panel}]}>
            <View style={[s.skImg, {backgroundColor: t.overlay}]} />
            <View style={[s.skLine, {width: '70%', backgroundColor: t.overlay}]} />
            <View style={[s.skLine, {width: '46%', backgroundColor: t.overlay}]} />
            <Animated.View pointerEvents="none" style={[s.skGlint, {transform: [
              {translateX: sweep.interpolate({inputRange: [0, 1], outputRange: [-140, 260]})}, {skewX: '-22deg'}]}]} />
          </View>
        </View>
      ))}
    </View>
  );
}

const s = StyleSheet.create({
  tagRow: {flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 6, marginBottom: 10},
  refreshRow: {flexDirection: 'row', marginTop: 4, marginBottom: 10},
  gridWrap: {flexDirection: 'row', alignItems: 'flex-start'},
  col: {flex: 1},
  pCard: {padding: 8, marginBottom: 10, borderRadius: 18, overflow: 'hidden'},
  poster: {width: '100%', height: 138, borderRadius: 10},
  rateRow: {flexDirection: 'row', alignItems: 'center', marginTop: 2, height: 16},
  btnRow: {flexDirection: 'row', marginTop: 6},
  skCard: {borderWidth: 1, borderRadius: 18, padding: 10, overflow: 'hidden'},
  skImg: {height: 138, borderRadius: 10, marginBottom: 10},
  skLine: {height: 10, borderRadius: 5, marginBottom: 6},
  skGlint: {position: 'absolute', top: -40, bottom: -40, width: 50, backgroundColor: 'rgba(255,255,255,.5)', borderRadius: 16},
});
