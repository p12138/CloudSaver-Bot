// 品牌图标系统：4 套「黑底流光白云」图标（青白/紫粉/金橙/冰蓝流光）
// 与 Android 桌面 launcher 图标同源——同一张 PNG 同时供桌面与应用内使用，保证 100% 一致。
// 切换：应用内立即预览 + AsyncStorage 持久化；桌面图标在下次冷启动时才切换（重启生效）。
import React, {createContext, useContext, useEffect, useState} from 'react';
import {View, Text, TouchableOpacity, StyleSheet, Image} from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import {useTheme} from './ThemeContext';
import {tick} from './haptics';
import {useToast} from './toast';
import {IconSwitch} from './native/IconSwitch';

export type BrandKey = 'flux' | 'aurora' | 'ember' | 'glacier';

export interface BrandIcon {
  key: BrandKey;
  name: string;
  sub: string;
  emoji: string;
  glyph: string;
}

export const BRAND_ICONS: Record<BrandKey, BrandIcon> = {
  flux: {key: 'flux', name: '流光云', sub: 'FLUX CLOUD', emoji: '☁', glyph: '✦'},
  aurora: {key: 'aurora', name: '极光云', sub: 'AURORA', emoji: '🌌', glyph: '✧'},
  ember: {key: 'ember', name: '熔金云', sub: 'EMBER CLOUD', emoji: '🔥', glyph: '◆'},
  glacier: {key: 'glacier', name: '冰川云', sub: 'GLACIER', emoji: '❄', glyph: '◈'},
};

export const BRAND_ORDER: BrandKey[] = ['flux', 'aurora', 'ember', 'glacier'];

interface BrandCtx {
  icon: BrandKey;
  setIcon: (k: BrandKey) => void;
}
const Ctx = createContext<BrandCtx>({icon: 'flux', setIcon: () => {}});
const KEY = 'csw.brand';

export function BrandProvider({children}: {children: React.ReactNode}) {
  const [icon, setIconState] = useState<BrandKey>('flux');
  const {show} = useToast();
  useEffect(() => {
    AsyncStorage.getItem(KEY).then(v => {
      const k = (v && v in BRAND_ICONS) ? v as BrandKey : 'flux';
      setIconState(k);
      // 冷启动才真正切换桌面 alias —— 实现"下次重启生效"
      IconSwitch.setIcon(k).catch(() => {});
    }).catch(() => {});
  }, []);
  const setIcon = (k: BrandKey) => {
    setIconState(k); // 应用内立即预览
    AsyncStorage.setItem(KEY, k).catch(() => {}); // 记录，等下次冷启动切桌面
    show(`已选择「${BRAND_ICONS[k].name}」，重启 App 后桌面图标生效`);
  };
  return <Ctx.Provider value={{icon, setIcon}}>{children}</Ctx.Provider>;
}

export const useBrand = () => useContext(Ctx);

/** 各图标对应的统一 PNG（与桌面 launcher 同源，Metro 静态 require） */
const ICON_IMG: Record<BrandKey, any> = {
  flux: require('./assets/icons/flux.png'),
  aurora: require('./assets/icons/aurora.png'),
  ember: require('./assets/icons/ember.png'),
  glacier: require('./assets/icons/glacier.png'),
};

/** 品牌徽标：直接显示与桌面同款的插画 PNG，不再用 emoji+圆环，保证桌面/应用内 100% 一致。size 为整体边长（像素数值） */
export function BrandGlyph({iconKey, size = 38}: {iconKey?: BrandKey; size?: number}) {
  const {theme: t} = useTheme();
  const {icon} = useBrand();
  const key = iconKey || icon;
  return (
    <View style={[bs.base, {
      width: size, height: size, borderRadius: Math.round(size * 0.24),
      borderColor: t.dark ? 'rgba(255,255,255,.18)' : 'rgba(0,0,0,.12)',
      backgroundColor: t.dark ? '#000000' : '#000000',
      shadowColor: t.accent, shadowOpacity: 0.28, shadowRadius: 12, elevation: 4,
    }]}>
      <Image source={ICON_IMG[key] || ICON_IMG.flux} resizeMode="contain"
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
          <TouchableOpacity key={k} onPressIn={() => tick(8)} onPress={() => setIcon(k)} activeOpacity={0.8}>
            <View style={[
              bs.swWrap,
              active && [bs.swActive, {
                borderColor: t.accent,
                backgroundColor: t.dark ? 'rgba(255,255,255,.08)' : 'rgba(0,0,0,.06)',
                shadowColor: t.accent, shadowOpacity: 0.35, shadowRadius: 12, elevation: 5,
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
