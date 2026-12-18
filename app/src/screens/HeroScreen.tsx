import React, {useState} from 'react';
import {View, Text, Image, ScrollView, TouchableOpacity, StyleSheet, Dimensions} from 'react-native';
import {useNavigation, useRoute} from '@react-navigation/native';
import {BlurView} from '@react-native-community/blur';
import {api} from '../api';
import {tick} from '../haptics';
import {useToast} from '../toast';

const H = Dimensions.get('window').height;

/**
 * Rex 风格沉浸式影视详情页：满屏海报 + 渐变遮罩 + 斜体大标题 + 毛玻璃信息浮层。
 * 视觉语言仿 Rex，业务动作全部走 CloudSaver 自己的真实接口，不照抄任何第三方文案/动作。
 * 所有字段来自 /api/search 的真实返回，无造假数据。
 */
export default function HeroScreen() {
  const navigation = useNavigation();
  const {show} = useToast();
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

  // 纯 View 分层模拟底部渐变遮罩：无新依赖、无百分比 transform（规避 0.3.4 闪退根因）
  const shade = Array.from({length: 10}, (_, i) => i);

  return (
    <View style={s.root}>
      {poster ? null : <View style={s.posterFallback} />}
      {poster ? <Image source={{uri: poster}} style={s.poster} resizeMode="cover" /> : null}
      <View style={s.topShade} />
      <View style={s.shadeWrap} pointerEvents="none">
        {shade.map(i => (
          <View key={i} style={[s.shadeBar, {backgroundColor: `rgba(6,5,4,${0.05 + i * 0.075})`}]} />
        ))}
      </View>

      <TouchableOpacity activeOpacity={0.8} onPressIn={() => tick(8)} onPress={() => navigation.goBack()}
        style={s.back} accessibilityRole="button" accessibilityLabel="返回">
        <Text style={s.backText}>‹</Text>
      </TouchableOpacity>

      <ScrollView style={s.scroll} contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
        <View style={{height: H * 0.30}} />
        <Text style={s.kicker}>CLOUD LIBRARY · 影视详情</Text>
        <Text style={s.title}>{title}</Text>
        <View style={s.tagRow}>
          {year ? <View style={s.tag}><Text style={s.tagText}>{year}</Text></View> : null}
          {rate ? <View style={[s.tag, s.tagRate]}><Text style={[s.tagText, s.tagRateText]}>★ {rate}</Text></View> : null}
          {types.map((tp, i) => <View key={i} style={s.tag}><Text style={s.tagText}>{tp}</Text></View>)}
        </View>

        {desc ? (
          <View style={s.glassCard}>
            <BlurView blurType="dark" blurAmount={18}
              reducedTransparencyFallbackColor="rgba(14,12,10,0.86)" style={s.glassFill} />
            <Text style={s.glassEyebrow}>真实检索信息</Text>
            <Text style={s.glassDesc} numberOfLines={4}>{desc}</Text>
            <View style={s.statRow}>
              <View style={s.stat}><Text style={s.statNum}>{found}</Text><Text style={s.statLabel}>检索到</Text></View>
              <View style={s.stat}><Text style={s.statNum}>{matched}</Text><Text style={s.statLabel}>匹配本片</Text></View>
              <View style={s.stat}><Text style={[s.statNum, {color: '#8FD6A9'}]}>{alive}</Text><Text style={s.statLabel}>有效资源</Text></View>
            </View>
          </View>
        ) : null}

        <View style={s.actionRow}>
          <TouchableOpacity activeOpacity={0.85} onPressIn={() => { if (!adding && keyword) tick(8); }} onPress={joinWatch} disabled={adding || !keyword}
            style={[s.action, s.actionPrimary, (adding || !keyword) && {opacity: 0.55}]}>
            <Text style={s.actionIcon}>🔖</Text>
            <Text style={[s.actionTitle, s.actionPrimaryText]}>{adding ? '加入中…' : '加入追更'}</Text>
            <Text style={[s.actionSub, s.actionPrimaryText]}>定时探测新集</Text>
          </TouchableOpacity>
          <TouchableOpacity activeOpacity={0.85} onPressIn={() => tick(8)} onPress={() => navigation.goBack()} style={s.action}>
            <Text style={s.actionIcon}>⇩</Text>
            <Text style={s.actionTitle}>去转存</Text>
            <Text style={s.actionSub}>返回选择资源</Text>
          </TouchableOpacity>
        </View>
        <Text style={s.foot}>海报与信息来自公开影视数据源 · 资源以搜索结果为准</Text>
      </ScrollView>
    </View>
  );
}

const s = StyleSheet.create({
  root: {flex: 1, backgroundColor: '#000000'},
  poster: {position: 'absolute', top: 0, left: 0, right: 0, bottom: 0},
  posterFallback: {position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, backgroundColor: '#1A1A1A'},
  topShade: {position: 'absolute', top: 0, left: 0, right: 0, height: 140, backgroundColor: 'rgba(0,0,0,0.45)'},
  shadeWrap: {position: 'absolute', left: 0, right: 0, bottom: 0, height: H * 0.72, justifyContent: 'flex-end'},
  shadeBar: {width: '100%', height: H * 0.072},
  back: {position: 'absolute', top: 46, left: 18, zIndex: 5, width: 42, height: 42, borderRadius: 21,
    alignItems: 'center', justifyContent: 'center', backgroundColor: 'rgba(0,0,0,0.42)',
    borderWidth: 1, borderColor: 'rgba(255,255,255,0.22)'},
  backText: {color: '#FFF', fontSize: 30, lineHeight: 32, marginTop: -3},
  scroll: {flex: 1},
  content: {paddingHorizontal: 20, paddingBottom: 40},
  kicker: {color: '#FFFFFF', fontSize: 11, fontWeight: '800', letterSpacing: 2.4, marginBottom: 10},
  title: {color: '#FFF', fontSize: 36, fontWeight: '900', fontStyle: 'italic', lineHeight: 46,
    textShadowColor: 'rgba(0,0,0,0.55)', textShadowOffset: {width: 0, height: 2}, textShadowRadius: 12},
  tagRow: {flexDirection: 'row', flexWrap: 'wrap', marginTop: 16, marginBottom: 20},
  tag: {borderWidth: 1, borderColor: 'rgba(255,255,255,0.28)', borderRadius: 15, paddingHorizontal: 12,
    paddingVertical: 6, marginRight: 8, marginBottom: 8, backgroundColor: 'rgba(255,255,255,0.08)'},
  tagText: {color: 'rgba(255,255,255,0.9)', fontSize: 12, fontWeight: '600'},
  tagRate: {borderColor: 'rgba(255,255,255,0.75)', backgroundColor: 'rgba(255,255,255,0.16)'},
  tagRateText: {color: '#FFFFFF'},
  glassCard: {borderWidth: 1, borderColor: 'rgba(255,255,255,0.18)', borderRadius: 18,
    padding: 18, marginBottom: 20, overflow: 'hidden'},
  glassFill: {position: 'absolute', top: 0, left: 0, right: 0, bottom: 0},
  glassEyebrow: {color: '#FFFFFF', fontSize: 10, fontWeight: '800', letterSpacing: 2, marginBottom: 10},
  glassDesc: {color: 'rgba(255,255,255,0.92)', fontSize: 13, lineHeight: 21},
  statRow: {flexDirection: 'row', marginTop: 16, paddingTop: 14, borderTopWidth: 1, borderTopColor: 'rgba(255,255,255,0.14)'},
  stat: {flex: 1, alignItems: 'center'},
  statNum: {color: '#FFF', fontSize: 22, fontWeight: '900'},
  statLabel: {color: 'rgba(255,255,255,0.6)', fontSize: 10, marginTop: 3},
  actionRow: {flexDirection: 'row'},
  action: {flex: 1, marginRight: 10, minHeight: 96, borderRadius: 18, alignItems: 'center', justifyContent: 'center',
    borderWidth: 1, borderColor: 'rgba(255,255,255,0.24)', backgroundColor: 'rgba(255,255,255,0.08)'},
  actionPrimary: {borderColor: '#FFFFFF', backgroundColor: 'rgba(255,255,255,0.20)'},
  actionIcon: {fontSize: 24, marginBottom: 6},
  actionTitle: {color: '#FFF', fontSize: 15, fontWeight: '800'},
  actionPrimaryText: {color: '#FFFFFF'},
  actionSub: {color: 'rgba(255,255,255,0.62)', fontSize: 11, marginTop: 3},
  foot: {color: 'rgba(255,255,255,0.42)', fontSize: 10, textAlign: 'center', marginTop: 18, lineHeight: 15},
});
