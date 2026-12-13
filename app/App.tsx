import React, {useEffect, useState} from 'react';
import {ActivityIndicator, StatusBar, StyleSheet, View} from 'react-native';
import {SafeAreaProvider} from 'react-native-safe-area-context';
import {DarkTheme, DefaultTheme, NavigationContainer} from '@react-navigation/native';
import {createNativeStackNavigator} from '@react-navigation/native-stack';
import {createBottomTabNavigator} from '@react-navigation/bottom-tabs';

import {ThemeProvider, useTheme} from './src/ThemeContext';
import {AuthProvider} from './src/AuthContext';
import {api} from './src/api';

import AuthScreen from './src/screens/AuthScreen';
import SearchScreen from './src/screens/SearchScreen';
import WatchScreen from './src/screens/WatchScreen';
import DriveScreen from './src/screens/DriveScreen';
import WechatScreen from './src/screens/WechatScreen';
import SettingsScreen from './src/screens/SettingsScreen';
import ModelScreen from './src/screens/ModelScreen';

const Stack = createNativeStackNavigator();
const Tab = createBottomTabNavigator();

function MainTabs() {
  const {theme: t} = useTheme();
  return (
    <Tab.Navigator
      screenOptions={{
        tabBarActiveTintColor: t.accent,
        tabBarInactiveTintColor: t.muted,
        tabBarStyle: {backgroundColor: t.panel, borderTopColor: t.line},
        headerStyle: {backgroundColor: t.panel},
        headerTintColor: t.text,
        headerTitleStyle: {fontWeight: '700'},
      }}>
      <Tab.Screen name="Search" component={SearchScreen} options={{title: '搜索转存'}} />
      <Tab.Screen name="Watch" component={WatchScreen} options={{title: '追更'}} />
      <Tab.Screen name="Drive" component={DriveScreen} options={{title: '网盘'}} />
      <Tab.Screen name="Wechat" component={WechatScreen} options={{title: '微信'}} />
      <Tab.Screen name="Settings" component={SettingsScreen} options={{title: '设置'}} />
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
    api.load()
      .then(() => setLoggedIn(Boolean(api.sid || api.token)))
      .catch(() => {})
      .finally(() => setReady(true));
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
    <View style={s.root}>
      <SafeAreaProvider>
        <ThemeProvider>
          <RootStack
            loggedIn={loggedIn}
            onLogin={() => setLoggedIn(true)}
            onLogout={logout}
          />
        </ThemeProvider>
      </SafeAreaProvider>
    </View>
  );
}

const s = StyleSheet.create({
  root: {flex: 1},
  loading: {flex: 1, alignItems: 'center', justifyContent: 'center'},
});
