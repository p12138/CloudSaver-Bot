import React, {useEffect, useRef, useState} from 'react';
import {ActivityIndicator, Animated, Platform, StatusBar, StyleSheet, TouchableOpacity, View} from 'react-native';
import {GestureHandlerRootView} from 'react-native-gesture-handler';
import {BlurView} from '@react-native-community/blur';
import {SafeAreaProvider} from 'react-native-safe-area-context';
import {DarkTheme, DefaultTheme, NavigationContainer} from '@react-navigation/native';
import {createNativeStackNavigator} from '@react-navigation/native-stack';
import {createBottomTabNavigator} from '@react-navigation/bottom-tabs';

import {ThemeProvider, useTheme} from './src/ThemeContext';
import {ToastProvider} from './src/toast';
import {GlassProvider, useGlass} from './src/glass';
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

const Stack = createNativeStackNavigator();
const Tab = createBottomTabNavigator();

/** 顶部导航按钮：选中胶囊底 + 按压缩放反馈（scale 用数值，规避 0.3.4 闪退根因）。 */
function CapsuleTabButton({onPress, accessibilityState, children}: any) {
  const focused = accessibilityState?.selected;
  const {theme: t} = useTheme();
  const scale = useRef(new Animated.Value(1)).current;
  const press = () => Animated.timing(scale, {toValue: 0.90, duration: 80, useNativeDriver: true}).start();
  const release = () => Animated.timing(scale, {toValue: 1, duration: 130, useNativeDriver: true}).start();
  const capBg = t.dark ? 'rgba(255,255,255,0.10)' : 'rgba(43,39,35,0.08)';
  return (
    <Animated.View style={{flex: 1, transform: [{scale}]}}>
      <TouchableOpacity accessibilityRole="tab" accessibilityState={{selected: !!focused}}
        onPress={() => { release(); onPress && onPress(); }}
        onPressIn={press} onPressOut={release} activeOpacity={1}
        style={{flex: 1, alignItems: 'center', justifyContent: 'center'}}>
        <View style={{minWidth: 86, paddingVertical: 7, borderRadius: 14, alignItems: 'center', justifyContent: 'center',
          backgroundColor: focused ? capBg : 'transparent'}}>
          {children}
        </View>
      </TouchableOpacity>
    </Animated.View>
  );
}

function MainTabs() {
  const {theme: t} = useTheme();
  const {blur, mode} = useGlass();
  return (
    <Tab.Navigator
      screenOptions={{
        // 各 Screen 已自带标题栏，隐藏导航 header 避免双重标题
        headerShown: false,
        tabBarButton: CapsuleTabButton,
        tabBarActiveTintColor: t.accent,
        tabBarInactiveTintColor: t.dark ? '#6E665C' : '#A8A199',
        // bottom-tabs 6.x 无 tabBarPosition，用绝对定位把 tab bar 顶到最上方
        tabBarStyle: {
          position: 'absolute', top: 8, left: 12, right: 12,
          height: 60, borderRadius: 18, borderWidth: 1, borderColor: t.glassBorder,
          backgroundColor: 'transparent', overflow: 'hidden', elevation: 0,
          shadowColor: 'rgba(43,39,35,0.12)', shadowOpacity: 0.30, shadowRadius: 22,
        },
        tabBarBackground: () => (
          <View pointerEvents="none" style={{position: 'absolute', top: 0, left: 0, right: 0, bottom: 0}}>
            <BlurView key={`${blur}-${mode}`} blurType={t.dark ? 'dark' : 'light'} blurAmount={blur}
              reducedTransparencyFallbackColor={t.dark ? 'rgba(16,14,11,0.92)' : 'rgba(255,255,255,0.92)'}
              style={{position: 'absolute', top: 0, left: 0, right: 0, bottom: 0}} />
            {mode === 'glass' && (
              <View style={{position: 'absolute', top: 0, left: 0, right: 0, bottom: 0,
                backgroundColor: t.dark ? 'rgba(16,14,11,1)' : 'rgba(255,255,255,1)',
                opacity: (blur / 25) * 0.22}} />
            )}
          </View>
        ),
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
      // 安卓端开箱即用：自动拉起 App 内置后端并走回环自连，
      // 无需用户手填地址（截图里把端口填成 18790 就会连不上）。
      if (Platform.OS === 'android') {
        try {
          const res = await PythonService.start(LOCAL_HOST, LOCAL_PORT, api.token || '');
          const started = res.startsWith('started') || res === 'already-running';
          // 无配置，或之前存的是本机地址（端口可能填错）——统一纠正到本机内置服务。
          if (started && (!api.base || isLocalAddress(api.base))) {
            await api.setBase(LOCAL_BASE);
            // uvicorn 在后台线程启动，给一点时间完成 listen，避免首个探测失败。
            await new Promise(r => setTimeout(r, 800));
          }
        } catch (_) {
          // 启动失败不影响后续：若用户已配置外部服务器地址仍可正常使用。
        }
      }
      setLoggedIn(Boolean(api.sid || api.token));
      setReady(true);
    })().catch(() => setReady(true));
  }, []);

  const logout = () => {
    api.logout().catch(() => {});
    setLoggedIn(false);
  };

  if (!ready) {
    return (
      <View style={[s.loading, {backgroundColor: '#0d1117'}]}>
        <ActivityIndicator color="#6ee7b7" size="large" />
      </View>
    );
  }

  return (
    <GestureHandlerRootView style={s.root}>
      <SafeAreaProvider>
        <ThemeProvider>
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
        </ThemeProvider>
      </SafeAreaProvider>
    </GestureHandlerRootView>
  );
}

const s = StyleSheet.create({
  root: {flex: 1},
  loading: {flex: 1, alignItems: 'center', justifyContent: 'center'},
});
