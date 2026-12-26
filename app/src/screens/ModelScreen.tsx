import React, {useEffect, useState} from 'react';
import {View, Text, TouchableOpacity, ScrollView, StyleSheet} from 'react-native';
import {api} from '../api';
import {useTheme} from '../ThemeContext';
import {tick} from '../haptics';
import {Screen, Btn, Field, PanelHead, Toggle, ToastBridge} from '../components';
import GlassBottomBar, {glassLensStyle} from '../GlassBottomBar';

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
    <View style={{flex: 1}}>
    <Screen title="模型配置" topInset={false} bottomPad={112}>
      <PanelHead eyebrow="AI Engine" title="模型配置"
        desc="接入大模型，让 CloudSaver 理解自然语言指令。" />
      <View style={[glassLensStyle(t.dark), {marginBottom: 14, padding: 16}]}>
        <Toggle label="启用 AI 对话" value={enabled} onChange={setEnabled} />

        {presets.length ? <ScrollView horizontal style={s.presets}>
          {presets.map((p: any, i: number) => {
            const name = typeof p === 'string' ? p : (p.name || p.label || '');
            const url = typeof p === 'string' ? '' : (p.base_url || '');
            return <TouchableOpacity key={i} onPressIn={() => { if (url) tick(8); }} onPress={() => url && setBaseUrl(url)}
              style={[s.preset, {borderColor: t.glassBorder, backgroundColor: t.ghost}]}>
              <Text style={{color: t.textDim, fontSize: 12}}>{name}</Text>
            </TouchableOpacity>;
          })}
        </ScrollView> : null}

        <Field label="Base URL" value={baseUrl} onChange={setBaseUrl} placeholder="https://api.example.com/v1" />
        <Field label="API Key" value={key} onChange={setKey} placeholder="sk-..." secure />
        <Field label="模型" value={model} onChange={setModel} placeholder="model name" />
        <Field label="最大工具轮数" value={rounds} onChange={setRounds} placeholder="4" />

        {models.length ? <ScrollView horizontal style={s.presets}>
          {models.map(m => <TouchableOpacity key={m} onPressIn={() => tick(8)} onPress={() => setModel(m)} style={[s.preset, {borderColor: t.glassBorder, backgroundColor: t.ghost}]}>
            <Text style={{color: t.textDim, fontSize: 12}}>{m}</Text>
          </TouchableOpacity>)}
        </ScrollView> : null}

      </View>
      <ToastBridge text={msg} tone={tone} />
    </Screen>
    <GlassBottomBar>
      <Btn compact title="拉取模型" kind="glass" onPress={fetchModels} />
      <Btn compact title="测试" onPress={test} />
      <Btn compact title="保存" kind="primary" onPress={save} />
    </GlassBottomBar>
    </View>
  );
}

const s = StyleSheet.create({
  presets: {marginBottom: 12},
  preset: {borderWidth: 1, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 7, marginRight: 6},
  btnRow: {gap: 28, flexDirection: 'row', flexWrap: 'wrap', marginTop: 20, marginBottom: 20},
});
