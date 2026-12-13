import React, {useEffect, useState} from 'react';
import {View, Text, StyleSheet, Alert} from 'react-native';
import {api} from '../api';
import {useTheme} from '../ThemeContext';
import {Screen, Card, Btn, Field, Notice, Row} from '../components';

interface WatchItem {
  keyword: string; save_path: string; source: string; max_new_per_run: number;
  enabled: boolean; mode: string; share_url: string;
}

export default function WatchScreen({embedded = false}: {embedded?: boolean}) {
  const {theme: t} = useTheme();
  const [items, setItems] = useState<WatchItem[]>([]);
  const [stats, setStats] = useState<any>({});
  const [adding, setAdding] = useState(false);
  const [kw, setKw] = useState('');
  const [path, setPath] = useState('');
  const [maxN, setMaxN] = useState('3');
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);

  const load = () => api.get('/api/watch').then((d: any) => { setItems(d.items || []); setStats(d.stats || {}); })
    .catch((e: any) => setMsg(e.message || String(e)));
  useEffect(() => { load(); }, []);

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

  return (
    <Screen title="追更" embedded={embedded}>
      <View style={s.btnRow}>
        <Btn title={adding ? '取消' : '+ 新增追更'} kind={adding ? 'default' : 'primary'} onPress={() => setAdding(v => !v)} />
      </View>

      {adding ? <Card>
        <Field label="关键词" value={kw} onChange={setKw} placeholder="要追的片名/关键词" />
        <Field label="保存目录" value={path} onChange={setPath} placeholder="/来自：分享/影视" />
        <Field label="每轮最多转存" value={maxN} onChange={setMaxN} placeholder="3" />
        <Btn title="添加" kind="primary" onPress={add} loading={busy} />
      </Card> : null}

      {items.length === 0 && !adding ? <Notice text="还没有追更项，点右上角新增" /> : null}

      {items.map(item => {
        const st = stats[item.keyword];
        return (
          <Card key={item.keyword}>
            <Text style={[s.kw, {color: t.text}]}>{item.keyword}</Text>
            <Row label="模式" value={item.mode === 'share' ? '分享链接' : '关键词'} />
            <Row label="保存目录" value={item.save_path || '/'} />
            <Row label="每轮上限" value={String(item.max_new_per_run)} />
            <Row label="状态" value={item.enabled ? '启用' : '停用'} />
            {st ? <Row label="快照" value={`新增 ${st.new ?? 0} / 共 ${st.total ?? 0}`} /> : null}
            <View style={s.btnRow}>
              <Btn title="立即追更" kind="primary" onPress={() => run(item.keyword)} />
              <Btn title="删除" kind="danger" onPress={() => remove(item.keyword)} />
            </View>
          </Card>
        );
      })}

      {msg ? <Notice text={msg} /> : null}
    </Screen>
  );
}

const s = StyleSheet.create({ kw: {fontSize: 16, fontWeight: '700', marginBottom: 8}, btnRow: {flexDirection: 'row', marginBottom: 12} });
