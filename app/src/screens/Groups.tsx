import React, {useState, useEffect} from 'react';
import {View, Text} from 'react-native';
import {useNavigation} from '@react-navigation/native';
import {api} from '../api';
import {Segmented, Screen, SectionTitle, Notice, Plate, DashboardHero, MetricTile, FeatureCard, ProgressRail} from '../components';
import {BrandGlyph, BRAND_ICONS, useBrand} from '../brand';
import {useTheme} from '../ThemeContext';
import SearchScreen from './SearchScreen';
import WatchScreen from './WatchScreen';
import DriveScreen from './DriveScreen';
import WechatScreen from './WechatScreen';
import SettingsScreen from './SettingsScreen';

/** 顶栏：品牌徽标 + CLOUDSAVER + 当前图标副标题（对应原型 header） */
function BrandBar() {
  const {theme: t} = useTheme();
  const {icon} = useBrand();
  return (
    <View style={{marginHorizontal: 12, marginTop: 6, paddingHorizontal: 16, paddingVertical: 12,
      borderRadius: 18, borderWidth: 1, borderColor: t.glassBorder,
      backgroundColor: t.panel, overflow: 'hidden'}}>
      <View pointerEvents="none" style={{position: 'absolute', left: 0, top: 0, bottom: 0, width: 4, backgroundColor: t.accent}} />
      <View pointerEvents="none" style={{position: 'absolute', top: -50, right: -24, width: 150, height: 150, borderRadius: 75, backgroundColor: t.glow}} />
      <View style={{flexDirection: 'row', alignItems: 'center'}}>
        <BrandGlyph size={40} />
        <View style={{marginLeft: 12, flex: 1}}>
          <Text style={{color: t.text, fontSize: 18, fontWeight: '900', letterSpacing: 2.4}}>CLOUDSAVER</Text>
          <Text style={{color: t.accent, fontSize: 10, letterSpacing: 2.2, marginTop: 2}}>{BRAND_ICONS[icon].sub.toUpperCase()}</Text>
        </View>
        <View style={{paddingHorizontal: 10, paddingVertical: 5, borderRadius: 12, borderWidth: 1, borderColor: t.accent, backgroundColor: t.ghost}}>
          <Text style={{color: t.accent, fontSize: 10, fontWeight: '700'}}>{BRAND_ICONS[icon].name}</Text>
        </View>
      </View>
    </View>
  );
}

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
  const openTile = (k: string) => {
    if (k === 'search' || k === 'watch') setMediaTab(k);
    else if (k === 'drive') setTab('drive');
    else if (k === 'local') (navigation as any).navigate('Local');
  };
  return (
    <View style={{flex: 1, backgroundColor: t.bg}}>
      <View style={{height: 58}} />
      <BrandBar />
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
              ]}
              value={mediaTab}
              onChange={setMediaTab}
            />
            {mediaTab === 'home' ? <MediaHome onOpen={openTile} /> :
              mediaTab === 'search' ? <SearchScreen embedded /> : <WatchScreen embedded />}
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
      <View style={{height: 58}} />
      <BrandBar />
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
