import React, {createContext, useContext} from 'react';

interface AuthCtxValue {
  /** 退出登录：清会话并把界面切回登录页 */
  signOut: () => void;
}

const AuthCtx = createContext<AuthCtxValue>({signOut: () => {}});

export const AuthProvider = AuthCtx.Provider;
export const useAuth = () => useContext(AuthCtx);
