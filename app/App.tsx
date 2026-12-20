import React, {useEffect, useState} from 'react';
import {Image, Platform, StatusBar, StyleSheet, Text, View} from 'react-native';
import {GestureHandlerRootView} from 'react-native-gesture-handler';
import {SafeAreaProvider} from 'react-native-safe-area-context';
import {DarkTheme, DefaultTheme, NavigationContainer} from '@react-navigation/native';
import {createNativeStackNavigator} from '@react-navigation/native-stack';
import {createBottomTabNavigator} from '@react-navigation/bottom-tabs';

import {ThemeProvider, useTheme} from './src/ThemeContext';
import {LiquidProvider} from './src/liquid';
import {ToastProvider} from './src/toast';
import {GlassProvider} from './src/glass';
import {HapticsProvider} from './src/HapticsContext';
import {LiquidTabBar} from './src/liquidNav';
import {BrandProvider} from './src/brand';
import {AuthProvider} from './src/AuthContext';
import {api} from './src/api';
import {TabIcon} from './src/components';
import {
  PythonService,
  LOCAL_HOST,
  LOCAL_PORT,
  LOCAL_BASE,
  isLocalAddress,
} from './src/native/PythonService';

import AuthScreen from './src/screens/AuthScreen';
import {NetdiskGroup, SettingsGroup} from './src/screens/Groups';
import LocalServiceScreen from './src/screens/LocalServiceScreen';
import ModelScreen from './src/screens/ModelScreen';
import HeroScreen from './src/screens/HeroScreen';

const Stack = createNativeStackNavigator();
const Tab = createBottomTabNavigator();

function MainTabs() {
  const {theme: t} = useTheme();
  return (
    <Tab.Navigator
      tabBar={(props: any) => <LiquidTabBar {...props} />}
      screenOptions={{
        // 各 Screen 已自带标题栏，隐藏导航 header 避免双重标题
        headerShown: false,
        headerStyle: {backgroundColor: t.panel},
        headerTintColor: t.text,
        headerTitleStyle: {fontWeight: '700'},
      }}>
      <Tab.Screen name="Netdisk" component={NetdiskGroup} options={{
        title: '网盘',
        tabBarIcon: ({focused, color}) => <TabIcon kind="netdisk" color={focused ? t.accent : color} size={22} />,
      }} />
      <Tab.Screen name="Settings" component={SettingsGroup} options={{
        title: '设置',
        tabBarIcon: ({focused, color}) => <TabIcon kind="setting" color={focused ? t.accent : color} size={22} />,
      }} />
      <Tab.Screen name="Local" component={LocalServiceScreen} options={{
        title: '本机服务',
        tabBarIcon: ({focused, color}) => <TabIcon kind="local" color={focused ? t.accent : color} size={22} />,
      }} />
    </Tab.Navigator>
  );
}

function RootStack({loggedIn, onLogin, onLogout}: {
  loggedIn: boolean; onLogin: () => void; onLogout: () => void;
}) {
  const {theme: t} = useTheme();
  const navTheme = {
    ...(t.dark ? DarkTheme : DefaultTheme),
    colors: {
      primary: t.accent,
      background: t.bg,
      card: t.panel,
      text: t.text,
      border: t.line,
      notification: t.gold,
    },
  };
  return (
    <>
      <StatusBar
        barStyle={t.dark ? 'light-content' : 'dark-content'}
        backgroundColor={t.panel}
      />
      <NavigationContainer theme={navTheme}>
        <AuthProvider value={{signOut: onLogout}}>
          {loggedIn ? (
            <Stack.Navigator>
              <Stack.Screen
                name="Main"
                component={MainTabs}
                options={{headerShown: false, title: 'CloudSaver'}}
              />
              <Stack.Screen name="Model" component={ModelScreen} options={{title: '模型配置'}} />
              <Stack.Screen name="Hero" component={HeroScreen} options={{headerShown: false}} />
            </Stack.Navigator>
          ) : (
            <Stack.Navigator>
              <Stack.Screen name="Auth" options={{headerShown: false}}>
                {() => <AuthScreen onDone={onLogin} />}
              </Stack.Screen>
            </Stack.Navigator>
          )}
        </AuthProvider>
      </NavigationContainer>
    </>
  );
}

export default function App() {
  const [loggedIn, setLoggedIn] = useState(false);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    (async () => {
      await api.load();
      // 先把内存地址准备好，UI 立刻渲染；后端启动放到后台，不再阻塞首屏。
      if (Platform.OS === 'android' && (!api.base || isLocalAddress(api.base))) {
        api.base = LOCAL_BASE;
        api.setBase(LOCAL_BASE).catch(() => {});
      }
      setLoggedIn(Boolean(api.sid || api.token));
      setReady(true);

      if (Platform.OS !== 'android') { api.markBackendReady(); return; }
      (async () => {
        try {
          const res = await PythonService.start(LOCAL_HOST, LOCAL_PORT, api.token || '');
          const started = res.startsWith('started') || res === 'already-running';
          if (started && (!api.base || isLocalAddress(api.base))) {
            api.base = LOCAL_BASE;
            api.setBase(LOCAL_BASE).catch(() => {});
          }
          const deadline = Date.now() + 5000;
          while (Date.now() < deadline) {
            try {
              const r = await fetch(`${LOCAL_BASE}/api/health`, {headers: {Accept: 'application/json'}});
              if (r.ok) break;
            } catch (_) {}
            await new Promise(r => setTimeout(r, 120));
          }
        } catch (_) {
          // 启动失败不阻塞 UI：请求层会在超时后自己放行，外部服务器地址仍可正常使用。
        }
        api.markBackendReady();
      })();
    })().catch(() => { api.markBackendReady(); setReady(true); });
  }, []);

  const logout = () => {
    api.clearSessionCred();
    api.logout().catch(() => {});
    setLoggedIn(false);
  };

  if (!ready) {
    return (
      <View style={[s.loading, {backgroundColor: '#0d1117'}]}>
        <Image source={require('./src/assets/icons/flux.png')} resizeMode="contain" style={s.bootLogo} />
        <Text style={s.bootBrand}>CLOUDSAVER</Text>
        <Text style={s.bootSub}>Your media, everywhere.</Text>
      </View>
    );
  }

  return (
    <GestureHandlerRootView style={s.root}>
      <SafeAreaProvider>
        <ThemeProvider>
          <HapticsProvider>
          <LiquidProvider>
            <GlassProvider>
            <ToastProvider>
              <BrandProvider>
                <RootStack
                  loggedIn={loggedIn}
                  onLogin={() => setLoggedIn(true)}
                  onLogout={logout}
                />
              </BrandProvider>
            </ToastProvider>
            </GlassProvider>
          </LiquidProvider>
          </HapticsProvider>
        </ThemeProvider>
      </SafeAreaProvider>
    </GestureHandlerRootView>
  );
}

const s = StyleSheet.create({
  root: {flex: 1},
  loading: {flex: 1, alignItems: 'center', justifyContent: 'center'},
  bootLogo: {width: 96, height: 96, marginBottom: 20},
  bootBrand: {color: '#6ee7b7', fontSize: 22, fontWeight: '800', letterSpacing: 2},
  bootSub: {color: '#7d8b88', fontSize: 12, marginTop: 10, letterSpacing: 1},
});
