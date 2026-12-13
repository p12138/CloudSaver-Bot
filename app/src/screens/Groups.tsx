import React, {useState} from 'react';
import {View} from 'react-native';
import {Segmented} from '../components';
import {useTheme} from '../ThemeContext';
import SearchScreen from './SearchScreen';
import WatchScreen from './WatchScreen';
import DriveScreen from './DriveScreen';
import WechatScreen from './WechatScreen';
import SettingsScreen from './SettingsScreen';

/** 网盘类：搜索转存 / 追更 / 网盘 */
export function NetdiskGroup() {
  const {theme: t} = useTheme();
  const [tab, setTab] = useState('search');
  return (
    <View style={{flex: 1, backgroundColor: t.bg, paddingTop: 58}}>
      <Segmented
        items={[
          {key: 'search', label: '搜索转存'},
          {key: 'watch', label: '追更'},
          {key: 'drive', label: '网盘'},
        ]}
        value={tab}
        onChange={setTab}
      />
      <View style={{flex: 1}}>
        {tab === 'search' ? <SearchScreen embedded /> :
          tab === 'watch' ? <WatchScreen embedded /> :
            <DriveScreen embedded />}
      </View>
    </View>
  );
}

/** 设置类：微信 / 设置 */
export function SettingsGroup() {
  const {theme: t} = useTheme();
  const [tab, setTab] = useState('settings');
  return (
    <View style={{flex: 1, backgroundColor: t.bg, paddingTop: 58}}>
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
