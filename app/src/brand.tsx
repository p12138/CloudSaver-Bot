// 品牌图标系统：4 套「科技 × 生活」插画图标（青绿云盘/靛蓝书签/琥珀暖杯/深紫胶片）
// 与 Android 桌面 launcher 图标同源——同一张 PNG 同时供桌面与应用内使用，保证 100% 一致。
// 切换通过 AsyncStorage 持久化，全局 BrandProvider 供导航/设置共用。
import React, {createContext, useContext, useEffect, useState} from 'react';
import {View, Text, TouchableOpacity, StyleSheet, Image} from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import {useTheme} from './ThemeContext';
import {IconSwitch} from './native/IconSwitch';

export type BrandKey = 'nest' | 'bookmark' | 'cup' | 'reel';

export interface BrandIcon {
  key: BrandKey;
  name: string;
  sub: string;
  emoji: string;
  glyph: string;
}

export const BRAND_ICONS: Record<BrandKey, BrandIcon> = {
  nest: {key: 'nest', name: '云上小屋', sub: 'CLOUD NEST', emoji: '🏠', glyph: '⌂'},
  bookmark: {key: 'bookmark', name: '追更书签', sub: 'WATCH MARK', emoji: '🔖', glyph: '◆'},
  cup: {key: 'cup', name: '暖杯同步', sub: 'DAILY SYNC', emoji: '☕', glyph: '◡'},
  reel: {key: 'reel', name: '放映胶片', sub: 'MEDIA REEL', emoji: '🎬', glyph: '◎'},
};

export const BRAND_ORDER: BrandKey[] = ['nest', 'bookmark', 'cup', 'reel'];

interface BrandCtx {
  icon: BrandKey;
  setIcon: (k: BrandKey) => void;
}
const Ctx = createContext<BrandCtx>({icon: 'nest', setIcon: () => {}});
const KEY = 'csw.brand';

export function BrandProvider({children}: {children: React.ReactNode}) {
  const [icon, setIconState] = useState<BrandKey>('nest');
  useEffect(() => {
    AsyncStorage.getItem(KEY).then(v => {
      if (v && v in BRAND_ICONS) setIconState(v as BrandKey);
    }).catch(() => {});
  }, []);
  const setIcon = (k: BrandKey) => {
    setIconState(k);
    AsyncStorage.setItem(KEY, k).catch(() => {});
    // 同步切换 Android 桌面图标（iOS 无此能力，封装内部安全返回）
    IconSwitch.setIcon(k).catch(() => {});
  };
  return <Ctx.Provider value={{icon, setIcon}}>{children}</Ctx.Provider>;
}

export const useBrand = () => useContext(Ctx);

/** 各图标对应的统一 PNG（与桌面 launcher 同源，Metro 静态 require） */
const ICON_IMG: Record<BrandKey, any> = {
  nest: require('./assets/icons/nest.png'),
  bookmark: require('./assets/icons/bookmark.png'),
  cup: require('./assets/icons/cup.png'),
  reel: require('./assets/icons/reel.png'),
};

/** 品牌徽标：直接显示与桌面同款的插画 PNG，不再用 emoji+圆环，保证桌面/应用内 100% 一致。size 为整体边长（像素数值） */
export function BrandGlyph({iconKey, size = 38}: {iconKey?: BrandKey; size?: number}) {
  const {theme: t} = useTheme();
  const {icon} = useBrand();
  const key = iconKey || icon;
  return (
    <View style={[bs.base, {
      width: size, height: size, borderRadius: Math.round(size * 0.24),
      borderColor: t.dark ? 'rgba(79,209,197,.45)' : 'rgba(14,156,143,.35)',
      backgroundColor: t.dark ? 'rgba(79,209,197,.14)' : 'rgba(14,156,143,.10)',
      shadowColor: t.accent, shadowOpacity: 0.35, shadowRadius: 14, elevation: 6,
    }]}>
      <Image source={ICON_IMG[key] || ICON_IMG.nest} resizeMode="contain"
        style={{width: '100%', height: '100%'}} />
    </View>
  );
}

/** 4 套图标横排切换器（设置页/顶部用） */
export function BrandSwitcher({compact = false}: {compact?: boolean}) {
  const {theme: t} = useTheme();
  const {icon, setIcon} = useBrand();
  return (
    <View style={bs.switchRow}>
      {BRAND_ORDER.map(k => {
        const active = k === icon;
        return (
          <TouchableOpacity key={k} onPress={() => setIcon(k)} activeOpacity={0.8}>
            <View style={[
              bs.swWrap,
              active && [bs.swActive, {
                borderColor: t.accent,
                backgroundColor: t.dark ? 'rgba(79,209,197,.16)' : 'rgba(14,156,143,.12)',
                shadowColor: t.accent, shadowOpacity: 0.4, shadowRadius: 12, elevation: 6,
              }],
            ]}>
              <BrandGlyph iconKey={k} size={compact ? 30 : 44} />
            </View>
            {!compact ? (
              <Text style={[bs.swName, {color: active ? t.accent : t.muted}]}>{BRAND_ICONS[k].name}</Text>
            ) : null}
          </TouchableOpacity>
        );
      })}
    </View>
  );
}

const bs = StyleSheet.create({
  base: {borderWidth: 1, position: 'relative', overflow: 'hidden', alignItems: 'center', justifyContent: 'center'},
  switchRow: {flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-around'},
  swWrap: {borderWidth: 1, borderColor: 'transparent', borderRadius: 16, padding: 4},
  swActive: {},
  swName: {fontSize: 11, textAlign: 'center', marginTop: 4, fontWeight: '600'},
});
