// MediaDetailSheet.tsx —— P2 刮削详情与分季选集
import React, {useEffect, useState} from 'react';
import {Image, Modal, Pressable, ScrollView, StyleSheet, Text, View} from 'react-native';
import {MediaItem} from '../api';
import {useTheme} from '../ThemeContext';
import {api} from '../api';
import {glassLensStyle} from '../GlassBottomBar';
import {formatBytes} from '../player/mediaLibrary';
import {formatTime, seasonKeys, sourceBadge} from '../player/mediaWall';
import {Btn} from '../components';

interface Props {
  item: MediaItem | null;
  onClose: () => void;
  onPlay: (path: string, title: string) => void;
}

export default function MediaDetailSheet({item, onClose, onPlay}: Props) {
  const {theme: t} = useTheme();
  const keys = item ? seasonKeys(item) : [];
  const [season, setSeason] = useState('');
  useEffect(() => {
    setSeason(item && keys.length ? keys[0] : '');
  }, [item && item.id]);

  if (!item) return null;
  const posterUrl = item.poster_key ? api.mediaPosterUrl(item.poster_key) : '';
  const episodes = (item.seasons && item.seasons[season]) || item.files || [];
  const typeLabel = item.type === 'tv' ? '剧集' : (item.type === 'unmatched' ? '待确认' : '电影');

  return (
    <Modal visible animationType="slide" transparent onRequestClose={onClose}>
      <View style={st.mask}>
        <Pressable style={st.maskHit} onPress={onClose} />
        <View style={[st.sheet, {backgroundColor: t.dark ? 'rgba(17,31,48,.97)' : 'rgba(255,255,255,.97)'}]}>
          <View style={st.head}>
            <Text style={[st.kicker, {color: '#E86A0C'}]}>DETAIL · 刮削元数据</Text>
            <Btn title="‹ 媒体库" kind="glass" compact lite onPress={onClose} />
          </View>
          <ScrollView showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled">
            <View style={st.hero}>
              {posterUrl ? (
                <Image source={{uri: posterUrl}} style={st.cover} resizeMode="cover" />
              ) : (
                <View style={[st.cover, st.coverEmpty, {backgroundColor: 'rgba(120,150,190,.22)'}]}>
                  <Text style={[st.coverTxt, {color: t.text}]}>{item.title || '待确认'}</Text>
                </View>
              )}
              <View style={{flex: 1, paddingLeft: 12}}>
                <Text style={[st.title, {color: t.text}]}>{item.title}</Text>
                <Text style={[st.meta, {color: t.muted}]}>
                  {[item.year, typeLabel].filter(Boolean).join(' · ')} · 来源 {item.source_label || sourceBadge(item.source)}
                </Text>
                <Text style={[st.rate, {color: '#E86A0C'}]}>{item.rate ? '★ ' + item.rate : '★ —'}</Text>
                {!!item.genres && item.genres.length > 0 ? (
                  <Text style={[st.meta, {color: t.muted}]} numberOfLines={2}>{item.genres.join(' / ')}</Text>
                ) : null}
                {item.skip && (item.skip.introEnd > 0 || item.skip.outroStart > 0) ? (
                  <Text style={[st.meta, {color: '#E86A0C'}]}>
                    本片 F06 · 片头 {item.skip.introEnd}s / 片尾 {item.skip.outroStart}s
                  </Text>
                ) : null}
                {!!item.summary ? (
                  <Text style={[st.summary, {color: t.muted}]} numberOfLines={4}>{item.summary}</Text>
                ) : null}
                {!!item.actors && item.actors.length > 0 ? (
                  <Text style={[st.meta, {color: t.muted}]} numberOfLines={1}>主演：{item.actors.slice(0, 4).join(' / ')}</Text>
                ) : null}
                {item.files && item.files.length > 0 ? (
                  <Btn title={'▶ 播放' + (episodes.length === 1 ? '正片' : '首集')} kind="primary" compact
                    onPress={() => episodes[0] && onPlay(episodes[0].path, item.title)} />
                ) : null}
              </View>
            </View>

            {keys.length > 1 ? (
              <ScrollView horizontal showsHorizontalScrollIndicator={false} style={st.seasonRow}>
                {keys.map(k => (
                  <Pressable key={k} onPress={() => setSeason(k)}
                    style={[st.seasonChip, glassLensStyle(t.dark), season === k && {borderColor: '#E86A0C'}]}>
                    <Text style={[st.seasonTxt, {color: season === k ? '#E86A0C' : t.text}]}>{k}</Text>
                  </Pressable>
                ))}
              </ScrollView>
            ) : null}

            <Text style={[st.section, {color: t.muted}]}>{season || '云盘文件'} · 共 {episodes.length} 项</Text>
            {episodes.map((f, i) => (
              <Pressable key={f.path + i} style={[st.epRow, glassLensStyle(t.dark)]}
                onPress={() => onPlay(f.path, item.title + ' · ' + f.label)}>
                <Text style={[st.epNo, {color: '#E86A0C'}]}>{f.label === '正片' ? 'FILE' : f.label}</Text>
                <View style={{flex: 1, paddingHorizontal: 8}}>
                  <Text style={[st.epName, {color: t.text}]} numberOfLines={1}>{f.name}</Text>
                  <Text style={[st.meta, {color: t.muted}]}>
                    {formatBytes(f.size)}{item.progress ? ' · 已看 ' + formatTime(item.progress) : ''}
                  </Text>
                </View>
                <Text style={[st.epGo, {color: '#E86A0C'}]}>播放 ›</Text>
              </Pressable>
            ))}
            <Text style={[st.honest, {color: t.muted}]}>CloudSaver · 仅读取本机 WebDAV /dav 片源</Text>
          </ScrollView>
        </View>
      </View>
    </Modal>
  );
}

const st = StyleSheet.create({
  mask: {flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(4,12,24,.55)'},
  maskHit: {flex: 1},
  sheet: {maxHeight: '84%', borderTopLeftRadius: 24, borderTopRightRadius: 24, paddingHorizontal: 16, paddingTop: 14},
  head: {flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10},
  kicker: {fontSize: 10, fontWeight: '800', letterSpacing: 1.4},
  hero: {flexDirection: 'row', marginBottom: 12},
  cover: {width: 92, height: 136, borderRadius: 12},
  coverEmpty: {alignItems: 'center', justifyContent: 'center', padding: 6},
  coverTxt: {fontSize: 12, fontWeight: '800', textAlign: 'center'},
  title: {fontSize: 20, fontWeight: '900', lineHeight: 26},
  meta: {fontSize: 11, lineHeight: 16, marginTop: 3},
  rate: {fontSize: 13, fontWeight: '800', marginTop: 4},
  summary: {fontSize: 11.5, lineHeight: 17, marginTop: 6},
  seasonRow: {flexDirection: 'row', marginBottom: 8},
  seasonChip: {paddingHorizontal: 12, paddingVertical: 7, borderRadius: 12, marginRight: 8},
  seasonTxt: {fontSize: 12, fontWeight: '800'},
  section: {fontSize: 11, fontWeight: '800', marginTop: 8, marginBottom: 6},
  epRow: {flexDirection: 'row', alignItems: 'center', padding: 10, marginBottom: 7, borderRadius: 14},
  epNo: {fontSize: 11, fontWeight: '800', minWidth: 52},
  epName: {fontSize: 12.5, fontWeight: '700'},
  epGo: {fontSize: 11, fontWeight: '800'},
  honest: {fontSize: 10, marginTop: 12, marginBottom: 24, opacity: 0.7},
});
