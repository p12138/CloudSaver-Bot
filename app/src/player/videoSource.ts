// videoSource.ts —— WebDAV 播放地址与 Basic 认证头构造(纯函数, 可单测)
export interface WebDAVStatus {
  host?: string;
  detected_hosts?: string[];
  port?: number;
  path?: string;
}

export interface WebDAVCred {
  username: string;
  password: string;
}

export function resolveWebdavHost(status: WebDAVStatus | null, manualHost: string): string {
  const h = manualHost.trim()
    || ((status && status.detected_hosts) || []).find(Boolean)
    || (status && status.host)
    || '';
  return String(h || '').trim();
}

export function resolveWebdavPort(status: WebDAVStatus | null, manualPort: string): number {
  return Number(manualPort) || Number(status && status.port) || 5246;
}

// 输入完整 http(s) 直链则原样返回; 否则按本机 WebDAV 地址拼接相对路径。
export function buildWebdavUrl(input: string, host: string, port: number, pathPrefix = '/dav'): string {
  const s = String(input || '').trim();
  if (/^https?:\/\//i.test(s)) {
    return s;
  }
  const pfx = pathPrefix.startsWith('/') ? pathPrefix : '/' + pathPrefix;
  const base = 'http://' + host + ':' + port + pfx;
  const rel = s.replace(/^\/+/, '');
  const joined = rel ? base + '/' + rel : base;
  return encodeURI(joined).replace(/#/g, '%23');
}

const B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';

function utf8Bytes(s: string): number[] {
  const enc = encodeURIComponent(s);
  const out: number[] = [];
  for (let i = 0; i < enc.length; i++) {
    if (enc[i] === '%') {
      out.push(parseInt(enc.slice(i + 1, i + 3), 16));
      i += 2;
    } else {
      out.push(enc.charCodeAt(i));
    }
  }
  return out;
}

export function base64Utf8(s: string): string {
  const bytes = utf8Bytes(s);
  let out = '';
  for (let i = 0; i < bytes.length; i += 3) {
    const a = bytes[i];
    const b = i + 1 < bytes.length ? bytes[i + 1] : 0;
    const c = i + 2 < bytes.length ? bytes[i + 2] : 0;
    out += B64[a >> 2] + B64[((a & 3) << 4) | (b >> 4)];
    out += i + 1 < bytes.length ? B64[((b & 15) << 2) | (c >> 6)] : '=';
    out += i + 2 < bytes.length ? B64[c & 63] : '=';
  }
  return out;
}

export function buildBasicAuth(username: string, password: string): string | undefined {
  if (!username) {
    return undefined;
  }
  return 'Basic ' + base64Utf8(username + ':' + password);
}
