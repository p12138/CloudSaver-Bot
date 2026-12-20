import {NativeModules, Platform} from 'react-native';

// PythonService 原生模块只在 Android（Chaquopy）实现；iOS 上从未注册。
// 若在 iOS 直接调用 Native.xxx（Native 为 undefined）会抛未捕获 JS 异常，
// 触发 RN ExceptionsManager.reportFatal -> 原生 abort，导致启动即闪退。
const Native = NativeModules.PythonService;
const available = Platform.OS === 'android' && !!Native;

const unavailable = (): Promise<string> =>
  Promise.reject(new Error('本机后端服务仅在 Android 可用'));

export const PythonService = {
  probe: (): Promise<string> => (available ? Native.probe() : unavailable()),
  start: (host: string, port: number, token: string): Promise<string> =>
    available ? Native.start(host, port, token) : unavailable(),
  stop: (): Promise<string> => (available ? Native.stop() : unavailable()),
  // status() 在 useLocalService 的 useEffect 里被无条件调用且 .then 处理，
  // iOS 上必须 resolve 一个安全值，避免任何异常冒到全局处理器。
  status: (): Promise<string> =>
    available ? Native.status() : Promise.resolve('unavailable'),
};

/** Parse a user-entered local address into host/port and the base URL to use. */
export function parseAddress(input: string): {host: string; port: number; base: string} | null {
  let s = (input || '').trim();
  if (!s) return null;
  s = s.replace(/^https?:\/\//i, '').replace(/\/.*$/, '');
  let host = s;
  let port = 8790;
  const m = s.match(/^(.*?):(\d{1,5})$/);
  if (m) {
    host = m[1];
    port = Number(m[2]);
  }
  if (!host || port < 1 || port > 65535) return null;
  return {host, port, base: `http://${host}:${port}`};
}

// App 内置后端默认回环地址（与服务端 csw_bootstrap.py 的 0.0.0.0:8790 对应）。
// 安卓端App内自连接走回环，端口固定 8790，避免用户手填错端口（如 18790）。
export const LOCAL_HOST = '127.0.0.1';
export const LOCAL_PORT = 8790;
export const LOCAL_BASE = `http://${LOCAL_HOST}:${LOCAL_PORT}`;

/** 判断一个已保存的地址是否指向本机；残缺/错端口的本机地址也要识别，交由启动逻辑纠正到 LOCAL_BASE。 */
export function isLocalAddress(base: string): boolean {
  const s = (base || '').trim().toLowerCase();
  // 只要以 127.* 或 localhost 开头（含输一半的 http://127.0、错端口 http://127.0.0.1:9999），
  // 一律判为本机，避免用户输错后 App 静默失效。远程域名/局域网 IP 不受影响。
  return /^https?:\/\/(127(\.|$)|localhost)/.test(s);
}
