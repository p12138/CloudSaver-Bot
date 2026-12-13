import React, {useEffect, useState} from 'react';
import {View, Text, TouchableOpacity, ScrollView, StyleSheet} from 'react-native';
import {api} from '../api';
import {useTheme} from '../ThemeContext';
import {Screen, Card, Btn, Field, Notice} from '../components';

export default function ModelScreen() {
  const {theme: t} = useTheme();
  const [enabled, setEnabled] = useState(false);
  const [baseUrl, setBaseUrl] = useState('');
  const [key, setKey] = useState('');
  const [model, setModel] = useState('');
  const [rounds, setRounds] = useState('4');
  const [presets, setPresets] = useState<any[]>([]);
  const [models, setModels] = useState<string[]>([]);
  const [msg, setMsg] = useState('');
  const [tone, setTone] = useState<'info' | 'ok' | 'err'>('info');

  useEffect(() => {
    api.get('/api/llm').then((d: any) => {
      setEnabled(!!d.enabled); setBaseUrl(d.base_url || ''); setKey(d.api_key || '');
      setModel(d.model || ''); setRounds(String(d.max_tool_rounds ?? 4));
      setPresets(Array.isArray(d.presets) ? d.presets : []);
    }).catch((e: any) => setMsg(e.message || String(e)));
  }, []);

  const save = async () => {
    try {
      const d = await api.post('/api/llm', {
        enabled, base_url: baseUrl.trim(), api_key: key.trim(), model: model.trim(),
        max_tool_rounds: Math.max(1, Number(rounds) || 4),
      });
      setMsg(`已保存${d.api_key ? `（Key: ${d.api_key}）` : ''}`); setTone('ok');
    } catch (e: any) { setMsg(e.message || String(e)); setTone('err'); }
  };

  const fetchModels = async () => {
    try {
      const d = await api.post('/api/llm/models', {base_url: baseUrl.trim(), api_key: key.trim()});
      setModels(d.models || []); setMsg(`拉到 ${d.models?.length || 0} 个模型`); setTone('ok');
    } catch (e: any) { setMsg(e.message || String(e)); setTone('err'); }
  };

  const test = async () => {
    try { await save(); const d = await api.post('/api/llm/test'); setMsg(d.message || '连接正常'); setTone('ok'); }
    catch (e: any) { setMsg(e.message || String(e)); setTone('err'); }
  };

  return (
    <Screen title="模型配置" topInset={false}>
      <Card>
        <TouchableOpacity style={s.toggleRow} onPress={() => setEnabled(v => !v)}>
          <Text style={[s.toggleLabel, {color: t.text}]}>启用 AI 对话</Text>
          <View style={[s.switch, {backgroundColor: enabled ? t.accent : t.line}]}>
            <View style={[s.knob, {transform: [{translateX: enabled ? 20 : 0}]}]} />
          </View>
        </TouchableOpacity>

        {presets.length ? <ScrollView horizontal style={s.presets}>
          {presets.map((p: any, i: number) => {
            const name = typeof p === 'string' ? p : (p.name || p.label || '');
            const url = typeof p === 'string' ? '' : (p.base_url || '');
            return <TouchableOpacity key={i} onPress={() => url && setBaseUrl(url)}
              style={[s.preset, {borderColor: t.line}]}>
              <Text style={{color: t.textDim, fontSize: 12}}>{name}</Text>
            </TouchableOpacity>;
          })}
        </ScrollView> : null}

        <Field label="Base URL" value={baseUrl} onChange={setBaseUrl} placeholder="https://api.example.com/v1" />
        <Field label="API Key" value={key} onChange={setKey} placeholder="sk-..." secure />
        <Field label="模型" value={model} onChange={setModel} placeholder="model name" />
        <Field label="最大工具轮数" value={rounds} onChange={setRounds} placeholder="4" />

        {models.length ? <ScrollView horizontal style={s.presets}>
          {models.map(m => <TouchableOpacity key={m} onPress={() => setModel(m)} style={[s.preset, {borderColor: t.line}]}>
            <Text style={{color: t.textDim, fontSize: 12}}>{m}</Text>
          </TouchableOpacity>)}
        </ScrollView> : null}

        <View style={s.btnRow}>
          <Btn title="拉取模型" onPress={fetchModels} />
          <Btn title="保存" kind="primary" onPress={save} />
          <Btn title="测试" onPress={test} />
        </View>
      </Card>
      {msg ? <Notice text={msg} tone={tone} /> : null}
    </Screen>
  );
}

const s = StyleSheet.create({
  toggleRow: {flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14},
  toggleLabel: {fontSize: 15, fontWeight: '600'},
  switch: {width: 44, height: 26, borderRadius: 13, padding: 3, justifyContent: 'center'},
  knob: {width: 20, height: 20, borderRadius: 10, backgroundColor: '#fff'},
  presets: {marginBottom: 12},
  preset: {borderWidth: 1, borderRadius: 5, paddingHorizontal: 10, paddingVertical: 6, marginRight: 6},
  btnRow: {flexDirection: 'row', flexWrap: 'wrap', marginTop: 6},
});
