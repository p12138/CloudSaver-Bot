import React, {useState} from 'react';
import {View, Text} from 'react-native';
import {Segmented} from '../components';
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
    <View style={{flexDirection: 'row', alignItems: 'center', paddingHorizontal: 14,
      paddingTop: 10, paddingBottom: 8, marginHorizontal: 10, marginTop: 6,
      borderRadius: 12, borderWidth: 1, borderColor: t.glassBorder,
      backgroundColor: t.panel, overflow: 'hidden'}}>
      <View pointerEvents="none" style={{position: 'absolute', top: 0, left: 14, width: 34, height: 2, borderRadius: 1, backgroundColor: t.accent}} />
      <BrandGlyph size={34} />
      <View style={{marginLeft: 10}}>
        <Text style={{color: t.text, fontSize: 15, fontWeight: '800', letterSpacing: 1.5}}>CLOUDSAVER</Text>
        <Text style={{color: t.muted, fontSize: 9, letterSpacing: 1.6}}>{BRAND_ICONS[icon].sub}</Text>
      </View>
    </View>
  );
}

/** 网盘类：影视（搜索转存 + 追更合并入口）/ 网盘 */
export function NetdiskGroup() {
  const {theme: t} = useTheme();
  const [tab, setTab] = useState('media');
  const [mediaTab, setMediaTab] = useState('search');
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
                {key: 'search', label: '搜索转存'},
                {key: 'watch', label: '追更'},
              ]}
              value={mediaTab}
              onChange={setMediaTab}
            />
            {mediaTab === 'search' ? <SearchScreen embedded /> : <WatchScreen embedded />}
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
