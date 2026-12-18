import React, {useState, useEffect} from 'react';
import {View, Text} from 'react-native';
import {useNavigation} from '@react-navigation/native';
import {api} from '../api';
import {Segmented, Screen, SectionTitle, Notice, Plate, DashboardHero, MetricTile, FeatureCard, ProgressRail} from '../components';
import {useTheme} from '../ThemeContext';
import SearchScreen from './SearchScreen';
import WatchScreen from './WatchScreen';
import DriveScreen from './DriveScreen';
import WechatScreen from './WechatScreen';
import SettingsScreen from './SettingsScreen';
import PosterWallScreen from './PosterWallScreen';

/** 网盘类：影视（搜索转存 + 追更合并入口）/ 网盘 */
/** 影视概览首页（L1 内容架构）：Hero + 真实统计 + 模块入口宫格 + 数据脉搏。 */
function MediaHome({onOpen}: {onOpen: (k: string) => void}) {
  const {theme: t} = useTheme();
  const [rules, setRules] = useState(0);
  const [active, setActive] = useState(0);
  useEffect(() => {
    api.get('/api/watch').then((d: any) => {
      const items = d.items || [];
      setRules(items.length);
      setActive(items.filter((i: any) => i.enabled).length);
    }).catch(() => {});
  }, []);
  const tiles = [
    {key: 'search', icon: '⌕', title: '全网搜索', desc: '多源聚合 · 一键转存', tone: 'accent' as const},
    {key: 'watch', icon: '▤', title: '追更中心', desc: '定时探测 · 自动沉淀', tone: 'gold' as const},
    {key: 'drive', icon: '▣', title: '网盘文件', desc: '目录浏览 · 分享管理', tone: 'ok' as const},
    {key: 'poster', icon: '▦', title: '海报墙', desc: '豆瓣/TMDB · 海报入库', tone: 'gold' as const},
    {key: 'local', icon: '◈', title: '本机服务', desc: '手机即服务器 · 局域网', tone: 'accent' as const},
  ];
  return (
    <Screen embedded>
      <DashboardHero eyebrow="Your Media Hub" title="影视中心"
        desc="搜索、转存、追更，一个面板掌控你的云端片库。" chip={`${active} 条追更中`} />
      <View style={{flexDirection: 'row', marginTop: 4}}>
        <View style={{flex: 1, marginRight: 8}}><MetricTile label="监控规则" value={String(rules)} sub="条规则" tone="accent" /></View>
        <View style={{flex: 1}}><MetricTile label="正在追更" value={String(active)} sub="条运行中" tone="ok" /></View>
      </View>
      <SectionTitle>快捷入口</SectionTitle>
      <View style={{flexDirection: 'row', flexWrap: 'wrap'}}>
        {tiles.map((x, i) => (
          <View key={x.key} style={{width: '48%', marginRight: i % 2 === 0 ? 8 : 0, marginBottom: 10}}>
            <FeatureCard icon={x.icon} title={x.title} desc={x.desc} tone={x.tone} onPress={() => onOpen(x.key)} />
          </View>
        ))}
      </View>
      <SectionTitle>数据脉搏</SectionTitle>
      <Plate>
        <Text style={{color: t.text, fontSize: 13, fontWeight: '700', marginBottom: 10}}>追更健康度</Text>
        <ProgressRail value={rules ? active / rules : 0} tone="accent" />
        <Text style={{color: t.muted, fontSize: 11, marginTop: 8}}>{active} / {rules} 条规则正在运行</Text>
      </Plate>
      <Notice text="点上方入口进入搜索转存或追更中心" />
    </Screen>
  );
}
export function NetdiskGroup() {
  const {theme: t} = useTheme();
  const navigation = useNavigation();
  const [tab, setTab] = useState('media');
  const [mediaTab, setMediaTab] = useState('home');
  // 追更页常驻：首次进入后保持挂载，切走只 display:none，避免每次切回重建列表/骨架屏/重拉数据造成一瞬卡顿。
  // 在同一个事件里同步置位 watchMounted，首次切入也不出现空白帧。
  const [watchMounted, setWatchMounted] = useState(false);
  const changeMediaTab = (k: string) => {
    if (k === 'watch') setWatchMounted(true);
    setMediaTab(k);
  };
  const openTile = (k: string) => {
    if (k === 'watch') setWatchMounted(true);
    if (k === 'search' || k === 'watch' || k === 'poster') setMediaTab(k);
    else if (k === 'drive') setTab('drive');
    else if (k === 'local') (navigation as any).navigate('Local');
  };
  return (
    <View style={{flex: 1, backgroundColor: t.bg}}>
      <View style={{height: 72}} />
      <Segmented
        items={[
          {key: 'media', label: '影视'},
          {key: 'drive', label: '网盘'},
        ]}
        value={tab}
        onChange={setTab}
      />
      <View style={{flex: 1}}>
        {tab === 'media' ? (
          <View style={{flex: 1}}>
            <Segmented
              items={[
                {key: 'home', label: '概览'},
                {key: 'search', label: '搜索转存'},
                {key: 'watch', label: '追更'},
                {key: 'poster', label: '海报墙'},
              ]}
              value={mediaTab}
              onChange={changeMediaTab}
            />
            {mediaTab === 'home' ? <MediaHome onOpen={openTile} /> :
              mediaTab === 'search' ? <SearchScreen embedded /> :
              mediaTab === 'poster' ? <PosterWallScreen embedded /> : null}
            {watchMounted ? (
              <View style={{flex: 1, display: mediaTab === 'watch' ? 'flex' : 'none'}}>
                <WatchScreen embedded active={mediaTab === 'watch'} />
              </View>
            ) : null}
          </View>
        ) : <DriveScreen embedded />}
      </View>
    </View>
  );
}

/** 设置类：微信 / 设置 */
export function SettingsGroup() {
  const {theme: t} = useTheme();
  const [tab, setTab] = useState('settings');
  return (
    <View style={{flex: 1, backgroundColor: t.bg}}>
      <View style={{height: 72}} />
      <Segmented
        items={[
          {key: 'settings', label: '设置'},
          {key: 'wechat', label: '微信'},
        ]}
        value={tab}
        onChange={setTab}
      />
      <View style={{flex: 1}}>
        {tab === 'settings' ? <SettingsScreen embedded /> : <WechatScreen embedded />}
      </View>
    </View>
  );
}
