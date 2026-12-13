import React, {useState} from 'react';
import {View, Text, TouchableOpacity, StyleSheet, Image} from 'react-native';
import {api} from '../api';
import {useTheme} from '../ThemeContext';
import {Screen, Card, Btn, Field, Notice} from '../components';

interface Result { index: number; title: string; url: string; size?: string; quality?: string; }

export default function SearchScreen({embedded = false}: {embedded?: boolean}) {
  const {theme: t} = useTheme();
  const [keyword, setKeyword] = useState('');
  const [data, setData] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [tone, setTone] = useState<'info' | 'ok' | 'err'>('info');

  const doSearch = async () => {
    setMsg(''); setData(null);
    if (!keyword.trim()) { setMsg('先输入片名'); setTone('err'); return; }
    setBusy(true);
    try {
      const d = await api.post('/api/search', {keyword: keyword.trim()});
      setData(d);
      if (!d.results?.length) { setMsg('没搜到资源'); setTone('info'); }
    } catch (e: any) { setMsg(e.message || String(e)); setTone('err'); }
    finally { setBusy(false); }
  };

  const save = async (index: number) => {
    setMsg('正在转存…'); setTone('info');
    try {
      const d = await api.post('/api/save', {keyword: keyword.trim(), index});
      setMsg(d.message || '已保存'); setTone('ok');
    } catch (e: any) { setMsg(e.message || String(e)); setTone('err'); }
  };

  const poster = data?.poster_url ? api.mediaUrl(data.poster_url) : '';

  return (
    <Screen title="搜索转存" embedded={embedded}>
      <Card>
        <Field label="片名" value={keyword} onChange={setKeyword} placeholder="想看什么？" />
        <Btn title={busy ? '搜索中…' : '搜索'} kind="primary" onPress={doSearch} loading={busy} />
      </Card>

      {data ? (
        <Card>
          <View style={s.posterRow}>
            {poster ? <Image source={{uri: poster}} style={s.poster} /> : null}
            <View style={s.meta}>
              <Text style={[s.title, {color: t.text}]}>{data.title || keyword}</Text>
              <Text style={[s.sub, {color: t.muted}]}>
                {[data.year, data.rating ? `★ ${data.rating}` : '', data.genre].filter(Boolean).join(' · ')}
              </Text>
            </View>
          </View>
        </Card>
      ) : null}

      {data?.results?.map((r: Result) => (
        <TouchableOpacity key={r.index} onPress={() => save(r.index)} style={[s.item, {borderColor: t.line, backgroundColor: t.panel}]}>
          <View style={[s.badge, {backgroundColor: t.accent}]}>
            <Text style={[s.badgeText, {color: t.onAccent}]}>{r.index}</Text>
          </View>
          <View style={s.itemBody}>
            <Text style={[s.itemTitle, {color: t.text}]} numberOfLines={2}>{r.title}</Text>
            <Text style={[s.itemMeta, {color: t.muted}]}>{[r.quality, r.size].filter(Boolean).join(' · ')}</Text>
          </View>
          <Text style={[s.save, {color: t.gold}]}>转存</Text>
        </TouchableOpacity>
      ))}

      {msg ? <Notice text={msg} tone={tone} /> : null}
    </Screen>
  );
}

const s = StyleSheet.create({
  posterRow: {flexDirection: 'row', alignItems: 'flex-start'},
  poster: {width: 84, height: 116, borderRadius: 4, backgroundColor: '#222'},
  meta: {marginLeft: 12, flex: 1},
  title: {fontSize: 17, fontWeight: '700', marginBottom: 6},
  sub: {fontSize: 13},
  item: {flexDirection: 'row', alignItems: 'center', borderWidth: 1, borderRadius: 6,
    padding: 12, marginBottom: 8},
  badge: {width: 28, height: 28, borderRadius: 4, alignItems: 'center', justifyContent: 'center'},
  badgeText: {fontWeight: '800', fontSize: 14},
  itemBody: {flex: 1, marginHorizontal: 12},
  itemTitle: {fontSize: 14},
  itemMeta: {fontSize: 12, marginTop: 3},
  save: {fontSize: 13, fontWeight: '600'},
});
