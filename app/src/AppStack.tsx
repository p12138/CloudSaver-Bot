// AppStack.tsx —— 方案 A「顺滑推进 Push」：自研栈过渡（480ms，cubic-bezier(.22,1,.36,1)）
// 新页从右 100%→0 滑入，旧页退到 -24% 并 opacity→0.70 + 轻压暗（dim .08）。
// 返回：反向播放（旧页（现 top）右滑出，下层回到 0 并恢复亮度）。
// 说明：Android 上 react-native-screens 的原生栈动画在这台真机实测不播（录屏只拍到跳帧），
// 因此改用 JS/Animated 实现，数值与 v14 方案 A 原型一致。只用到了 navigate/goBack/canGoBack/useRoute。
import React, {useEffect, useRef, useState} from 'react';
import {Animated, BackHandler, Easing, StyleSheet, View, useWindowDimensions} from 'react-native';
import {NavigationContext, NavigationRouteContext} from '@react-navigation/native';
import {useTheme} from './ThemeContext';
import GlassNavShell from './GlassNavShell';
import SettingsScreen from './screens/SettingsScreen';
import ModelScreen from './screens/ModelScreen';
import LocalServiceScreen from './screens/LocalServiceScreen';
import WechatScreen from './screens/WechatScreen';
import HeroScreen from './screens/HeroScreen';
import PlayerScreen from './screens/PlayerScreen';

export type AppScreenName = 'Main' | 'SettingsDetail' | 'Model' | 'Local' | 'Wechat' | 'Hero' | 'Player';

const SCREENS: Record<AppScreenName, React.ComponentType<any>> = {
  Main: GlassNavShell,
  SettingsDetail: SettingsScreen,
  Model: ModelScreen,
  Local: LocalServiceScreen,
  Wechat: WechatScreen,
  Hero: HeroScreen,
  Player: PlayerScreen,
};

type RouteAnim = {x: Animated.Value; op: Animated.Value; dim: Animated.Value};
type Route = {key: string; name: AppScreenName; params?: any; a: RouteAnim; hidden?: boolean};
type Actions = {push: (name: string, params?: any) => void; pop: () => void};

const DURATION = 480;
const EASE = Easing.bezier(0.22, 1, 0.36, 1);
const UNDER_SHIFT = 0.24;

function initialAnim(w: number): RouteAnim {
  return {x: new Animated.Value(w), op: new Animated.Value(1), dim: new Animated.Value(0)};
}

export default function AppStack() {
  const {theme: t} = useTheme();
  const {width} = useWindowDimensions();
  const widthRef = useRef(width);
  widthRef.current = width;
  const seqRef = useRef(0);
  const busyRef = useRef(false);
  const actionsRef = useRef<Actions>({push: () => {}, pop: () => {}});

  const [routes, setRoutes] = useState<Route[]>(() => [
    {key: 'main', name: 'Main', a: {x: new Animated.Value(0), op: new Animated.Value(1), dim: new Animated.Value(0)}},
  ]);
  const routesRef = useRef(routes);
  routesRef.current = routes;

  // ---- push: 新页先以 x=w 挂载（屏外），等 root onLayout 的下一帧再启动 480ms 推入 ----
  // 若立刻启动，JS/UI 线程正忙于挂载新页原生视图，动画头 200–300ms 会被卡掉（真机 16–20 帧掉帧）。
  const pendingRef = useRef<{prevKey: string; nextKey: string; w: number} | null>(null);

  const startPendingPush = (nextKey: string) => {
    const p = pendingRef.current;
    if (!p || p.nextKey !== nextKey) return;
    pendingRef.current = null;
    const rs = routesRef.current;
    const prev = rs.find(r => r.key === p.prevKey);
    const next = rs.find(r => r.key === p.nextKey);
    if (!prev || !next) { busyRef.current = false; return; }
    Animated.parallel([
      Animated.timing(prev.a.x, {toValue: -p.w * UNDER_SHIFT, duration: DURATION, easing: EASE, useNativeDriver: true}),
      // 性能：整页 opacity 会触发离屏整页重绘，改为只动纯色遮罩的透明度做压暗
      Animated.timing(prev.a.dim, {toValue: 0.12, duration: DURATION, easing: EASE, useNativeDriver: true}),
      Animated.timing(next.a.x, {toValue: 0, duration: DURATION, easing: EASE, useNativeDriver: true}),
    ]).start(() => {
      // 动画结束后把上层以外的页面移出渲染（组件保持挂载保留状态），避免底层残留视图/合成开销
      setRoutes(rs2 => rs2.map(r => (r.key === prev.key ? {...r, hidden: true} : r)));
      busyRef.current = false;
    });
  };

  const push = (name: string, params?: any) => {
    const screenName = name as AppScreenName;
    if (!SCREENS[screenName] || busyRef.current) return;
    const rs = routesRef.current;
    const prev = rs[rs.length - 1];
    const w = widthRef.current;
    const next: Route = {key: screenName + '_' + (++seqRef.current), name: screenName, params, a: initialAnim(w)};
    pendingRef.current = {prevKey: prev.key, nextKey: next.key, w};
    busyRef.current = true;
    setRoutes([...rs, next]);
  };

  // ---- pop: 顶层右滑出，下层从 -24% 回到 0 ----
  const pop = () => {
    const rs = routesRef.current;
    if (rs.length <= 1 || busyRef.current) return;
    const top = rs[rs.length - 1];
    const prev = rs[rs.length - 2];
    const w = widthRef.current;
    busyRef.current = true;
    // 重新显示下层页（保持上一帧停在 -24% / 0.7 的位置），再反向播放
    setRoutes(rs2 => rs2.map(r => (r.key === prev.key ? {...r, hidden: false} : r)));
    Animated.parallel([
      Animated.timing(top.a.x, {toValue: w, duration: DURATION, easing: EASE, useNativeDriver: true}),
      Animated.timing(prev.a.x, {toValue: 0, duration: DURATION, easing: EASE, useNativeDriver: true}),
      Animated.timing(prev.a.dim, {toValue: 0, duration: DURATION, easing: EASE, useNativeDriver: true}),
    ]).start(() => {
      setRoutes(routesRef.current.filter(r => r.key !== top.key));
      busyRef.current = false;
    });
  };

  actionsRef.current = {push, pop};

  // Android 硬件返回键：弹栈
  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (routesRef.current.length > 1) { actionsRef.current.pop(); return true; }
      return false;
    });
    return () => sub.remove();
  }, []);

  const topKey = routes[routes.length - 1]?.key;

  return (
    <View style={[st.root, {backgroundColor: t.bg}]}>
      {routes.map((r, i) => {
        const Comp = SCREENS[r.name];
        const isTop = r.key === topKey;
        // 仿 react-navigation 的 navigation 对象（本 App 只用到 navigate/goBack/canGoBack）
        const nav: any = {
          navigate: (name: string, params?: any) => actionsRef.current.push(name, params),
          push: (name: string, params?: any) => actionsRef.current.push(name, params),
          goBack: () => actionsRef.current.pop(),
          canGoBack: () => routesRef.current.length > 1,
          isFocused: () => routesRef.current[routesRef.current.length - 1]?.key === r.key,
          addListener: () => ({remove: () => {}}),
          removeListener: () => {},
          setOptions: () => {},
          getState: () => ({routes: routesRef.current.map(x => ({key: x.key, name: x.name, params: x.params})), index: routesRef.current.length - 1}),
        };
        return (
          <NavigationContext.Provider key={r.key} value={nav}>
            <NavigationRouteContext.Provider value={{key: r.key, name: r.name, params: r.params} as any}>
              <Animated.View
                pointerEvents={isTop ? 'auto' : 'none'}
                accessibilityElementsHidden={!isTop}
                importantForAccessibility={isTop ? 'auto' : 'no-hide-descendants'}
                onLayout={() => {
                  if (pendingRef.current && pendingRef.current.nextKey === r.key) {
                    // 双 rAF：让新页完成这一次挂载/布局的首帧后，再起动画时钟
                    requestAnimationFrame(() => requestAnimationFrame(() => startPendingPush(r.key)));
                  }
                }}
                style={[st.page, {zIndex: i + 1, transform: [{translateX: r.a.x}], display: r.hidden ? 'none' : 'flex'}]}>
                <View style={st.fill}><Comp /></View>
                <Animated.View pointerEvents="none" style={[st.fill, st.dim, {opacity: r.a.dim}]} />
              </Animated.View>
            </NavigationRouteContext.Provider>
          </NavigationContext.Provider>
        );
      })}
    </View>
  );
}

const st = StyleSheet.create({
  root: {flex: 1, overflow: 'hidden'},
  fill: {...StyleSheet.absoluteFillObject},
  page: {...StyleSheet.absoluteFillObject, overflow: 'hidden'},
  dim: {backgroundColor: '#06162B'},
});
