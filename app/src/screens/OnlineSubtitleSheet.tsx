// OnlineSubtitleSheet.tsx —— F16 在线字幕搜索（中文源优先，失败优雅降级）
import React, {useCallback, useEffect, useState} from 'react';
import {
  ActivityIndicator, Modal, Pressable, ScrollView, StyleSheet, Text, TextInput, View,
} from 'react-native';
import {api} from '../api';

interface OnlineSubtitleRow {
  source: string;
  source_name?: string;
  title: string;
  language: string;
  format: string;
  url: string;
  detail?: boolean;
}
interface OnlineSubtitleSource {
  id: string;
  name: string;
  ok: boolean;
  count: number;
  error?: string;
}
interface Props {
  visible: boolean;
  videoPath: string;
  onClose: () => void;
  onMounted: (name: string) => void;
}

const LANG_LABEL: Record<string, string> = {
  zh: '简体', 'zh-tw': '繁体', en: '英语', ja: '日语', ko: '韩语',
};

export default function OnlineSubtitleSheet({visible, videoPath, onClose, onMounted}: Props) {
  const [q, setQ] = useState('');
  const [rows, setRows] = useState<OnlineSubtitleRow[]>([]);
  const [sources, setSources] = useState<OnlineSubtitleSource[]>([]);
  const [loading, setLoading] = useState(false);
  const [busyUrl, setBusyUrl] = useState('');
  const [msg, setMsg] = useState('');

  const search = useCallback(async (text: string) => {
    setLoading(true);
    setMsg('');
    try {
      const d = await api.onlineSubtitleSearch(text, videoPath, 0);
      setRows(d.items || []);
      setSources(d.sources || []);
      if (!d.count) {
        const bad = (d.sources || []).filter(s => !s.ok);
        setMsg(bad.length ? '中文字幕源当前不可达，可稍后重试或放入同名字幕文件' : '未检索到匹配字幕，可缩短关键词重试');
      }
    } catch (e: any) {
      setMsg(e.message || String(e));
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, [videoPath]);

  useEffect(() => {
    if (!visible) return;
    const base = (videoPath.split('/').pop() || '')
      .replace(/\.[^.]+$/, '').replace(/[\s._\-]+/g, ' ').slice(0, 60);
    setQ(base);
    search(base);
  }, [visible, videoPath, search]);

  const download = async (row: OnlineSubtitleRow) => {
    if (row.detail) {
      setMsg('该结果需进入字幕库详情页，暂不支持自动提取；可换用射手或其他结果');
      return;
    }
    setBusyUrl(row.url);
    setMsg('');
    try {
      const res = await api.onlineSubtitleDownload(row.url, videoPath, row);
      onMounted(res.name || '在线字幕');
      onClose();
    } catch (e: any) {
      setMsg(e.message || String(e));
    } finally {
      setBusyUrl('');
    }
  };

  return (
    <Modal transparent visible={visible} animationType="fade" onRequestClose={onClose}>
      <View style={s.mask}>
        <View style={s.box}>
          <Text style={s.title}>F16 在线字幕搜索 · 中文源优先</Text>
          <Text style={s.sub} numberOfLines={1}>{videoPath}</Text>
          <View style={s.searchRow}>
            <TextInput value={q} onChangeText={setQ} onSubmitEditing={() => search(q)}
              placeholder="输入片名搜索字幕" placeholderTextColor="#8e9aab"
              autoCorrect={false} style={s.input} />
            <Pressable style={s.btn} onPress={() => search(q)} disabled={loading}>
              <Text style={s.btnTxt}>{loading ? '…' : '搜索'}</Text>
            </Pressable>
          </View>
          <View style={s.srcRow}>
            {sources.map(src => (
              <Text key={src.id} style={[s.src, src.ok ? s.srcOk : s.srcBad]}>
                {src.name} {src.ok ? src.count + '条' : '不可达'}
              </Text>
            ))}
          </View>
          {loading ? <ActivityIndicator color="#ff9447" style={{marginVertical: 18}} /> : (
            <ScrollView style={s.list}>
              {rows.map((row, i) => (
                <Pressable key={i} style={s.item} onPress={() => download(row)}
                  disabled={busyUrl === row.url}>
                  <View style={{flex: 1, paddingRight: 8}}>
                    <Text style={s.itemTitle} numberOfLines={1}>{row.title}</Text>
                    <Text style={s.itemMeta} numberOfLines={1}>
                      {row.source_name || row.source} · {LANG_LABEL[row.language] || row.language} · {row.format.toUpperCase()}
                    </Text>
                  </View>
                  <Text style={s.itemAct}>
                    {busyUrl === row.url ? '下载中' : (row.detail ? '详情' : '下载挂载')}
                  </Text>
                </Pressable>
              ))}
              {!rows.length && !!msg && <Text style={s.msg}>{msg}</Text>}
            </ScrollView>
          )}
          {!!msg && !!rows.length && <Text style={s.msg}>{msg}</Text>}
          <Pressable style={s.close} onPress={onClose}>
            <Text style={s.btnTxt}>关闭</Text>
          </Pressable>
        </View>
      </View>
    </Modal>
  );
}

const s = StyleSheet.create({
  mask: {flex: 1, backgroundColor: 'rgba(0,0,0,0.72)', alignItems: 'center', justifyContent: 'center', padding: 22},
  box: {width: '100%', maxWidth: 440, backgroundColor: 'rgba(17,25,38,0.97)',
    borderWidth: 1, borderColor: 'rgba(255,255,255,0.12)', borderRadius: 18, padding: 16},
  title: {fontSize: 15, fontWeight: '800', color: '#eef2f8'},
  sub: {fontSize: 11, color: '#8e9aab', marginTop: 3, marginBottom: 10},
  searchRow: {flexDirection: 'row', gap: 8, alignItems: 'center'},
  input: {flex: 1, backgroundColor: 'rgba(255,255,255,0.06)', borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.12)', borderRadius: 10, paddingHorizontal: 10,
    paddingVertical: 8, color: '#eef2f8', fontSize: 13},
  btn: {backgroundColor: 'rgba(255,148,71,0.18)', borderWidth: 1,
    borderColor: 'rgba(255,148,71,0.5)', borderRadius: 10, paddingHorizontal: 14, paddingVertical: 9},
  btnTxt: {color: '#ffb37a', fontSize: 12, fontWeight: '700'},
  srcRow: {flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 8},
  src: {fontSize: 10},
  srcOk: {color: '#4fd39a'},
  srcBad: {color: '#ffd06b'},
  list: {maxHeight: 260, marginTop: 8},
  item: {flexDirection: 'row', alignItems: 'center', backgroundColor: 'rgba(255,255,255,0.05)',
    borderWidth: 1, borderColor: 'rgba(255,255,255,0.09)', borderRadius: 10,
    paddingHorizontal: 10, paddingVertical: 9, marginBottom: 6},
  itemTitle: {fontSize: 12, fontWeight: '700', color: '#eef2f8'},
  itemMeta: {fontSize: 10, color: '#8e9aab', marginTop: 2},
  itemAct: {fontSize: 11, color: '#ff9d3d', fontWeight: '700'},
  msg: {fontSize: 11, color: '#ffd06b', marginVertical: 8},
  close: {alignItems: 'center', paddingVertical: 9, marginTop: 8,
    backgroundColor: 'rgba(255,255,255,0.06)', borderRadius: 10},
});
