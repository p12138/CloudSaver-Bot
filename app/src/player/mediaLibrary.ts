// mediaLibrary.ts —— 媒体库路径与体积格式化纯函数(可单测)
export const VIDEO_EXTS = [
  '.mp4', '.mkv', '.avi', '.mov', '.m2ts', '.ts', '.wmv', '.flv',
  '.webm', '.rmvb', '.mpg', '.mpeg', '.3gp', '.m4v', '.vob', '.ogv',
];

export function normalizeMediaPath(path: string): string {
  const s = String(path || '').replace(/\\/g, '/').trim();
  if (!s || s === '/') return '/';
  if (s.toLowerCase().startsWith('/dav/')) return normalizeMediaPath(s.slice(5));
  if (s.toLowerCase() === '/dav') return '/';
  const parts = s.split('/').filter(p => p && p !== '.');
  return '/' + parts.join('/');
}

export function isVideoPath(path: string): boolean {
  const lower = String(path || '').toLowerCase();
  const dot = lower.lastIndexOf('.');
  return dot >= 0 && VIDEO_EXTS.indexOf(lower.slice(dot)) >= 0;
}

export function parentMediaPath(path: string): string {
  const p = normalizeMediaPath(path);
  if (p === '/') return '/';
  const i = p.lastIndexOf('/');
  return i <= 0 ? '/' : p.slice(0, i);
}

export function joinMediaPath(base: string, name: string): string {
  const b = normalizeMediaPath(base);
  const n = String(name || '').replace(/^\/+/, '');
  if (!n) return b;
  return (b === '/' ? '/' : b + '/') + n;
}

export function formatBytes(n: number): string {
  const v = Number(n) || 0;
  if (v <= 0) return '—';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  let x = v;
  while (x >= 1024 && i < units.length - 1) { x /= 1024; i += 1; }
  return (x >= 10 || i === 0 ? Math.round(x) : Math.round(x * 10) / 10) + ' ' + units[i];
}
