import React, {useEffect, useState} from 'react';
import {View, Text, StyleSheet, Alert, Clipboard, TextInput} from 'react-native';
import {api} from '../api';
import {useTheme} from '../ThemeContext';
import {Screen, Card, Btn, Notice} from '../components';

interface DriveItem { name: string; path: string; fid: string; is_dir: boolean; size?: number; }

export default function DriveScreen({embedded = false}: {embedded?: boolean}) {
  const {theme: t} = useTheme();
  const [roots, setRoots] = useState<string[]>([]);
  const [path, setPath] = useState('');
  const [items, setItems] = useState<DriveItem[]>([]);
  const [msg, setMsg] = useState('');
  const [renameFor, setRenameFor] = useState<DriveItem | null>(null);
  const [newName, setNewName] = useState('');

  const list = (p: string) => api.get('/api/drive', {path: p}).then((d: any) => {
    if (d.detail) { setMsg(d.detail); return; }
    setPath(d.path || p); setItems(d.items || []); setRoots(d.allowed_roots || []);
  }).catch((e: any) => setMsg(e.message || String(e)));

  useEffect(() => { list(''); }, []);

  const share = async (item: DriveItem) => {
    try {
      const d = await api.post('/api/drive/share', {path: item.path});
      const text = d.passcode ? `${d.share_url} 提取码 ${d.passcode}` : d.share_url;
      Clipboard.setString(text);
      setMsg(`分享链接已复制：${text}`);
    } catch (e: any) { setMsg(e.message || String(e)); }
  };

  const del = (item: DriveItem) => {
    Alert.alert('删除', `确定删除「${item.name}」？文件将进入回收站。`, [
      {text: '取消', style: 'cancel'},
      {text: '删除', style: 'destructive', onPress: async () => {
        try {
          await api.post('/api/drive/delete', {path: item.path});
          Alert.alert('二次确认', '再确认一次才会真正删除（进回收站）。', [
            {text: '取消', onPress: () => api.post('/api/drive/delete/cancel')},
            {text: '确认删除', style: 'destructive', onPress: async () => {
              try { const d = await api.post('/api/drive/delete/confirm'); setMsg(d.message); list(path); }
              catch (e: any) { setMsg(e.message || String(e)); }
            }},
          ]);
        } catch (e: any) { setMsg(e.message || String(e)); }
      }},
    ]);
  };

  const doRename = async () => {
    if (!renameFor || !newName.trim()) return;
    try { const d = await api.post('/api/drive/rename', {path: renameFor.path, new_name: newName.trim()});
      setMsg(d.message); setRenameFor(null); list(path);
    } catch (e: any) { setMsg(e.message || String(e)); }
  };

  return (
    <Screen title="网盘管理" embedded={embedded}>
      <View style={s.pathBar}>
        <Text style={[s.path, {color: t.textDim}]}>当前：{path || '/'}</Text>
        <Btn title="上一级" onPress={() => {
          const parent = path.replace(/\/?[^/]+$/, '') || '/';
          list(parent || '/');
        }} />
      </View>
      {roots.length ? <Text style={[s.roots, {color: t.muted}]}>白名单：{roots.join('、')}</Text> : null}

      {items.map((item, i) => (
        <Card key={item.fid || i}>
          <Text style={[s.name, {color: t.text}]} numberOfLines={1}>{item.is_dir ? '📁 ' : '📄 '}{item.name}</Text>
          <View style={s.btnRow}>
            <Btn title="分享" onPress={() => share(item)} />
            <Btn title="重命名" onPress={() => { setRenameFor(item); setNewName(item.name); }} />
            <Btn title="删除" kind="danger" onPress={() => del(item)} />
          </View>
          {renameFor?.fid === item.fid ? <View style={s.rename}>
            <TextInput style={[s.input, {backgroundColor: t.inputBg, color: t.text, borderColor: t.line}]}
              value={newName} onChangeText={setNewName} />
            <Btn title="确定" kind="primary" onPress={doRename} />
          </View> : null}
        </Card>
      ))}
      {items.length === 0 ? <Notice text="这个目录是空的或无法访问" /> : null}
      {msg ? <Notice text={msg} /> : null}
    </Screen>
  );
}

const s = StyleSheet.create({
  pathBar: {flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6},
  path: {fontSize: 13, flex: 1},
  roots: {fontSize: 11, marginBottom: 12},
  name: {fontSize: 15, fontWeight: '600', marginBottom: 10},
  btnRow: {flexDirection: 'row'},
  rename: {flexDirection: 'row', marginTop: 10},
  input: {flex: 1, borderWidth: 1, borderRadius: 6, paddingHorizontal: 10, marginRight: 8},
});
