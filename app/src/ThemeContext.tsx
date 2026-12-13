import React, {createContext, useContext, useEffect, useState} from 'react';
import {Appearance, ColorSchemeName} from 'react-native';
import {THEMES, Theme, ThemeName, ThemeChoice} from './theme';
import {api} from './api';

interface Ctx {
  theme: Theme;
  name: ThemeChoice;
  setTheme: (n: ThemeChoice) => void;
}
const ThemeCtx = createContext<Ctx>({theme: THEMES.day, name: 'system', setTheme: () => {}});

/** 跟随系统时把系统配色解析成 day / night（系统未知时按白天取色） */
function systemThemeName(colorScheme: ColorSchemeName): ThemeName {
  return colorScheme === 'dark' ? 'night' : 'day';
}

export function ThemeProvider({children}: {children: React.ReactNode}) {
  const [choice, setChoice] = useState<ThemeChoice>('system');
  const [systemScheme, setSystemScheme] = useState<ColorSchemeName>(() => Appearance.getColorScheme());

  useEffect(() => {
    api.getTheme().then(setChoice).catch(() => {});
    const sub = Appearance.addChangeListener(({colorScheme}) => setSystemScheme(colorScheme));
    return () => sub.remove();
  }, []);

  const setTheme = (n: ThemeChoice) => { setChoice(n); api.setTheme(n).catch(() => {}); };
  const resolved: ThemeName = choice === 'system' ? systemThemeName(systemScheme) : choice;

  return <ThemeCtx.Provider value={{theme: THEMES[resolved], name: choice, setTheme}}>{children}</ThemeCtx.Provider>;
}

export const useTheme = () => useContext(ThemeCtx);
