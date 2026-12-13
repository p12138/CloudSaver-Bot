import React, {createContext, useContext, useEffect, useState} from 'react';
import {THEMES, Theme, ThemeName} from './theme';
import {api} from './api';

interface Ctx {
  theme: Theme;
  name: ThemeName;
  setTheme: (n: ThemeName) => void;
}
const ThemeCtx = createContext<Ctx>({theme: THEMES.night, name: 'night', setTheme: () => {}});

export function ThemeProvider({children}: {children: React.ReactNode}) {
  const [name, setName] = useState<ThemeName>('night');
  useEffect(() => { api.getTheme().then(setName).catch(() => {}); }, []);
  const setTheme = (n: ThemeName) => { setName(n); api.setTheme(n).catch(() => {}); };
  return <ThemeCtx.Provider value={{theme: THEMES[name], name, setTheme}}>{children}</ThemeCtx.Provider>;
}

export const useTheme = () => useContext(ThemeCtx);
