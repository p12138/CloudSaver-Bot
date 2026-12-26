import React, {useState} from 'react';
import {View, Text, Image, ScrollView, TouchableOpacity, StyleSheet} from 'react-native';
import {useNavigation, useRoute} from '@react-navigation/native';
import {BlurView} from '@react-native-community/blur';
import {api} from '../api';
import {tick} from '../haptics';
import {useToast} from '../toast';
import {useTheme} from '../ThemeContext';
import {LiquidBackdrop} from '../liquid';

/**
 * P6 极光玻璃风影视详情页（2026-12-25 改）：浅色极光玻璃，不再是深色海报沉浸页。
 * 字段全部来自 /api/search 的真实返回，无造假数据。
 */
export default function HeroScreen() {
  const navigation = useNavigation();
  const {show} = useToast();
  const {theme: t} = useTheme();
  const params: any = (useRoute().params as any) || {};
  const data = params.data || {};
  const keyword: string = params.keyword || '';
  const [adding, setAdding] = useState(false);

  const poster = data.poster_url ? api.mediaUrl(data.poster_url) : '';
  const title = data.movie?.title || data.title || keyword || '未命名';
  const year = data.movie?.year || '';
  const rate = data.movie?.rate || '';
  const types: string[] = Array.isArray(data.movie?.types) ? data.movie.types : [];
  const desc = data.info || '';
  const found = Number(data.total_found || 0);
  const alive = Number(data.total_alive || 0);
  const matched = Number(data.matched || 0);

  const joinWatch = async () => {
    if (!keyword || adding) return;
    setAdding(true);
    try {
      await api.post('/api/watch', {
        keyword, save_path: '', source: 'auto',
        max_new_per_run: 3, enabled: true, mode: 'keyword',
      });
      show(`已加入追更「${title}」`, 'ok');
    } catch (e: any) {
      show(e?.message || '加入追更失败', 'err');
    } finally { setAdding(false); }
  };

  return (
    <View style={[s.root, {backgroundColor: t.bg}]}>
      <LiquidBackdrop />
      <ScrollView style={s.scroll} contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
        <View style={{height: 46}} />
        <Text style={[s.kicker, {color: t.accent}]}>CLOUD LIBRARY · 影视详情</Text>
        <Text style={[s.title, {color: t.text}]}>{title}</Text>
        <View style={s.tagRow}>
          {year ? <View style={[s.tag, {borderColor: t.glassBorder, backgroundColor: t.panel}]}><Text style={[s.tagText, {color: t.text}]}>{year}</Text></View> : null}
          {rate ? <View style={[s.tag, {borderColor: t.accent, backgroundColor: t.overlay}]}><Text style={[s.tagText, {color: t.accent}]}>★ {rate}</Text></View> : null}
          {types.map((tp, i) => <View key={i} style={[s.tag, {borderColor: t.glassBorder, backgroundColor: t.panel}]}><Text style={[s.tagText, {color: t.text}]}>{tp}</Text></View>)}
        </View>

        {poster ? <Image source={{uri: poster}} style={s.posterCard} resizeMode="cover" /> : null}

        {desc ? (
          <View style={[s.glassCard, {borderColor: t.glassBorder}]}>
            <BlurView blurType={t.dark ? 'dark' : 'light'} blurAmount={18}
              reducedTransparencyFallbackColor={t.dark ? 'rgba(18,30,44,.86)' : 'rgba(255,255,255,.86)'} style={s.glassFill} />
            <View pointerEvents="none" style={s.glassHi} />
            <Text style={[s.glassEyebrow, {color: t.accent}]}>真实检索信息</Text>
            <Text style={[s.glassDesc, {color: t.textDim}]} numberOfLines={4}>{desc}</Text>
            <View style={[s.statRow, {borderTopColor: t.line}]}>
              <View style={s.stat}><Text style={[s.statNum, {color: t.text}]}>{found}</Text><Text style={[s.statLabel, {color: t.muted}]}>检索到</Text></View>
              <View style={s.stat}><Text style={[s.statNum, {color: t.text}]}>{matched}</Text><Text style={[s.statLabel, {color: t.muted}]}>匹配本片</Text></View>
              <View style={s.stat}><Text style={[s.statNum, {color: t.ok}]}>{alive}</Text><Text style={[s.statLabel, {color: t.muted}]}>有效资源</Text></View>
            </View>
          </View>
        ) : null}

        <View style={s.actionRow}>
          <TouchableOpacity activeOpacity={0.85} onPressIn={() => tick(8)} onPress={() => navigation.goBack()}
            style={[s.action, {borderColor: t.glassBorder, backgroundColor: t.panel}]}>
            <Text style={s.actionIcon}>⇩</Text>
            <Text style={[s.actionTitle, {color: t.text}]}>去转存</Text>
            <Text style={[s.actionSub, {color: t.muted}]}>返回选择资源</Text>
          </TouchableOpacity>
          <TouchableOpacity activeOpacity={0.85} onPressIn={() => { if (!adding && keyword) tick(8); }} onPress={joinWatch} disabled={adding || !keyword}
            style={[s.action, {borderColor: t.glassBorder, backgroundColor: t.dark ? 'rgba(255,138,58,.14)' : 'rgba(255,138,58,.14)'}, (adding || !keyword) && {opacity: 0.55}]}>
            <Text style={s.actionIcon}>🔖</Text>
            <Text style={[s.actionTitle, {color: t.text}]}>{adding ? '加入中…' : '加入追更'}</Text>
            <Text style={[s.actionSub, {color: t.muted}]}>定时探测新集</Text>
          </TouchableOpacity>
        </View>
        <Text style={[s.foot, {color: t.muted}]}>海报与信息来自公开影视数据源 · 资源以搜索结果为准</Text>
      </ScrollView>

      <TouchableOpacity activeOpacity={0.8} onPressIn={() => tick(8)} onPress={() => navigation.goBack()}
        style={[s.back, {backgroundColor: t.panel, borderColor: t.glassBorder}]} accessibilityRole="button" accessibilityLabel="返回">
        <Text style={[s.backText, {color: t.text}]}>‹</Text>
      </TouchableOpacity>
    </View>
  );
}

const s = StyleSheet.create({
  root: {flex: 1, overflow: 'hidden'},
  back: {position: 'absolute', top: 46, left: 18, zIndex: 5, width: 42, height: 42, borderRadius: 21,
    alignItems: 'center', justifyContent: 'center', borderWidth: 1},
  backText: {fontSize: 30, lineHeight: 32, marginTop: -3, textAlign: 'center', transform: [{translateX: -7}]},
  scroll: {flex: 1},
  content: {paddingHorizontal: 20, paddingBottom: 44},
  kicker: {fontSize: 11, fontWeight: '800', letterSpacing: 2.4, marginBottom: 10},
  title: {fontSize: 36, fontWeight: '900', fontStyle: 'italic', lineHeight: 46},
  tagRow: {flexDirection: 'row', flexWrap: 'wrap', marginTop: 14, marginBottom: 16},
  tag: {borderWidth: 1, borderRadius: 15, paddingHorizontal: 12, paddingVertical: 6, marginRight: 8, marginBottom: 8},
  tagText: {fontSize: 12, fontWeight: '600'},
  posterCard: {width: '100%', height: 210, borderRadius: 22, marginBottom: 16},
  glassCard: {borderWidth: 1, borderRadius: 22, padding: 18, marginBottom: 20, overflow: 'hidden'},
  glassFill: {position: 'absolute', top: 0, left: 0, right: 0, bottom: 0},
  glassHi: {position: 'absolute', top: 0, left: 0, right: 0, height: 1, backgroundColor: 'rgba(255,255,255,.9)'},
  glassEyebrow: {fontSize: 10, fontWeight: '800', letterSpacing: 2, marginBottom: 10},
  glassDesc: {fontSize: 13, lineHeight: 21},
  statRow: {flexDirection: 'row', marginTop: 16, paddingTop: 14, borderTopWidth: 1},
  stat: {flex: 1, alignItems: 'center'},
  statNum: {fontSize: 22, fontWeight: '900'},
  statLabel: {fontSize: 10, marginTop: 3},
  actionRow: {flexDirection: 'row'},
  action: {flex: 1, marginHorizontal: 5, minHeight: 96, borderRadius: 18, alignItems: 'center', justifyContent: 'center', borderWidth: 1},
  actionPrimary: {},
  actionIcon: {fontSize: 24, marginBottom: 6},
  actionTitle: {fontSize: 15, fontWeight: '800'},
  actionSub: {fontSize: 11, marginTop: 3},
  foot: {fontSize: 10, textAlign: 'center', marginTop: 18, lineHeight: 15},
});
