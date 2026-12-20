import AsyncStorage from '@react-native-async-storage/async-storage';
import {THEMES, ThemeName, ThemeChoice} from './theme';

const KEY_BASE = 'csw.baseUrl';
const KEY_SID = 'csw.sessionSid';
const KEY_TOKEN = 'csw.token';
const KEY_THEME = 'csw.theme';

// 不预置任何后端地址：首次打开必须由用户填写，避免把个人服务器地址打包分发
export const DEFAULT_BASE = '';

// 兼容旧调用：WebDAV 凭据改由会话派生（webdavCred），此内存变量仅保留 API 兼容。
let sessionCred: {u: string; p: string} | null = null;

export class ApiError extends Error {
  status: number;
  data: any;
  constructor(message: string, status = 0, data?: any) {
    super(message);
    this.status = status;
    this.data = data ?? null;
  }
}

class Api {
  base = DEFAULT_BASE;
  sid = '';
  token = '';
  private backendReady = false;
  private backendWaiters: Array<() => void> = [];

  async load() {
    const [base, sid, token] = await Promise.all([
      AsyncStorage.getItem(KEY_BASE),
      AsyncStorage.getItem(KEY_SID),
      AsyncStorage.getItem(KEY_TOKEN),
    ]);
    this.base = (base || DEFAULT_BASE).replace(/\/$/, '');
    this.sid = sid || '';
    this.token = token || '';
  }

  /** 本机后端启动期间，让页面先渲染，请求在底层短暂等待后端就绪。 */
  markBackendReady() {
    if (this.backendReady) return;
    this.backendReady = true;
    const waiters = this.backendWaiters.slice();
    this.backendWaiters = [];
    waiters.forEach(fn => fn());
  }

  private waitBackend(timeoutMs = 8000): Promise<void> {
    const local = /^https?:\/\/(127\.0\.0\.1|localhost)(:\d+)?\/?$/.test(this.base);
    if (!local || this.backendReady) return Promise.resolve();
    return new Promise<void>(resolve => {
      let done = false;
      const finish = () => { if (!done) { done = true; resolve(); } };
      const timer = setTimeout(finish, timeoutMs);
      this.backendWaiters.push(() => { clearTimeout(timer); finish(); });
    });
  }

  async setBase(url: string) {
    this.base = url.replace(/\/$/, '');
    await AsyncStorage.setItem(KEY_BASE, this.base);
  }

  async setToken(token: string) {
    this.token = token.trim();
    if (this.token) await AsyncStorage.setItem(KEY_TOKEN, this.token);
    else await AsyncStorage.removeItem(KEY_TOKEN);
  }

  async getTheme(): Promise<ThemeChoice> {
    const t = await AsyncStorage.getItem(KEY_THEME);
    // 兼容旧版本存的 5 套主题名：不在新集合内的值一律回退到跟随系统。
    if (t === 'system') return 'system';
    return (t && t in THEMES ? t as ThemeName : 'system') as ThemeChoice;
  }

  async setTheme(name: ThemeChoice) {
    await AsyncStorage.setItem(KEY_THEME, name);
  }

  private headers(extra: Record<string, string> = {}): Record<string, string> {
    const h: Record<string, string> = {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...extra,
    };
    if (this.token) h.Authorization = `Bearer ${this.token}`;
    if (this.sid) h.Cookie = `csw_session=${this.sid}`;
    return h;
  }

  /** 从 Set-Cookie 里抠出 csw_session 的值 */
  private captureCookie(res: Response) {
    // RN 的 Response.headers.get('set-cookie') 在部分实现里合并成一个字符串
    const raw = res.headers.get('set-cookie') || '';
    const m = raw.match(/csw_session=([^;]+)/);
    if (m) {
      this.sid = m[1];
      AsyncStorage.setItem(KEY_SID, this.sid);
    }
  }

  async request<T = any>(path: string, opts: {method?: string; body?: any} = {}): Promise<T> {
    const method = opts.method || 'GET';
    await this.waitBackend();
    let res: Response;
    try {
      res = await fetch(`${this.base}${path}`, {
        method,
        headers: this.headers(),
        body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      });
    } catch (e: any) {
      throw new ApiError(`连不上服务器：${e?.message || e}`);
    }
    this.captureCookie(res);
    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      let body: any = null;
      try {
        const j = await res.json();
        body = j;
        if (j?.detail) msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail);
      } catch (_) {}
      throw new ApiError(msg, res.status, body);
    }
    if (res.status === 204) return undefined as T;
    return (await res.json()) as T;
  }

  /** 兼容旧调用（已改会话派生凭据，见 webdavCred） */
  setSessionCred(username: string, password: string) { sessionCred = {u: username, p: password}; }
  getSessionCred() { return sessionCred; }
  clearSessionCred() { sessionCred = null; }

  /** 免密强制重置管理员账号（仅本机内置后端；远程后端无此路由会 404） */
  authForceReset(username: string, password: string) {
    return this.post<any>('/api/auth/force-reset', {username, password});
  }

  /** 当前是否连接本机内置后端 */
  isLocalBackend() {
    return /^https?:\/\/(127\.0\.0\.1|localhost)(:\d+)?\/?$/.test(this.base);
  }

  /** 夸克网盘 WebDAV（网易爆米花挂载） */
  webdavCred() { return this.get<any>('/api/webdav/cred'); }
  webdavStatus() { return this.get<any>('/api/webdav/status'); }
  webdavStart(port: number, host: string) { return this.post<any>('/api/webdav/start', {port, host}); }
  webdavStop() { return this.post<any>('/api/webdav/stop'); }
  webdavTranscode(enabled: boolean) { return this.post<any>('/api/webdav/transcode', {enabled}); }
  quarkTvLoginStart() { return this.post<any>('/api/quark/tv/login/start'); }
  quarkTvLoginStatus() { return this.get<any>('/api/quark/tv/login/status'); }

  /** 媒体源凭证（豆瓣登录态 / TMDB Key / 想看用户ID） */
  getMediaSettings() { return this.get<any>('/api/settings/media'); }
  saveMediaSettings(body: {douban_cookie?: string; tmdb_api_key?: string; douban_wish_users?: string[]}) {
    return this.post('/api/settings/media', body);
  }
  doubanLogin(username: string, password: string) {
    return this.post<any>('/api/douban/login', {username, password});
  }
  getPosterWall(keyword: string) {
    return this.get<any>('/api/poster-wall', {keyword});
  }
  getDoubanWish(limit = 30) {
    return this.get<any>('/api/douban/wish', {limit: String(limit)});
  }
  checkConnections() {
    return this.get<any>('/api/connections/check');
  }
  getDoubanDaily(tag = '热门', limit = 30) {
    return this.get<any>('/api/douban/daily', {tag, limit: String(limit)});
  }

  get<T = any>(p: string, query?: Record<string, string>) {
    if (query) {
      const qs = Object.entries(query).map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join('&');
      p = `${p}?${qs}`;
    }
    return this.request<T>(p);
  }
  post<T = any>(p: string, body?: any) { return this.request<T>(p, {method: 'POST', body}); }
  put<T = any>(p: string, body?: any) { return this.request<T>(p, {method: 'PUT', body}); }
  del<T = any>(p: string) { return this.request<T>(p, {method: 'DELETE'}); }

  async logout() {
    try { await this.post('/api/auth/logout'); } catch (_) {}
    this.sid = '';
    sessionCred = null;
    await AsyncStorage.removeItem(KEY_SID);
  }

  /** 图片（海报/二维码）的完整 URL，带会话 cookie 无法直接用于 <Image>，走 token 查询参数兜底 */
  mediaUrl(path: string): string {
    const sep = path.includes('?') ? '&' : '?';
    const t = this.token ? `${sep}token=${encodeURIComponent(this.token)}` : '';
    return `${this.base}${path}${t}`;
  }
}

export const api = new Api();
