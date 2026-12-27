// skipScope.ts —— P3 单片 F06 作用域解析与路径规范化(纯逻辑)
import {DEFAULT_SKIP_CONFIG, SkipConfig} from './skipLogic';

export interface ScopedSkip {
  config: SkipConfig;
  scope: 'file' | 'global' | 'default';
}

export function normalizeStatePath(path: string): string {
  let s = String(path || '').replace(/\\/g, '/').trim();
  try { s = decodeURIComponent(s); } catch (_) {}
  const idx = s.search(/\/dav(?=\/|$)/i);
  if (idx >= 0) s = s.slice(idx + 4);
  if (!s || s === '/') return '/';
  return '/' + s.split('/').filter(p => p && p !== '.').join('/');
}

export function isSkipConfigured(cfg?: SkipConfig | null): boolean {
  return Boolean(cfg && (Number(cfg.introEnd) > 0 || Number(cfg.outroStart) > 0));
}

export function resolveSkipScope(
  fileCfg?: SkipConfig | null,
  globalCfg?: SkipConfig | null,
): ScopedSkip {
  if (isSkipConfigured(fileCfg)) {
    const c = fileCfg as SkipConfig;
    return {
      config: {introEnd: Number(c.introEnd) || 0, outroStart: Number(c.outroStart) || 0,
        autoSkip: c.autoSkip !== false},
      scope: 'file',
    };
  }
  if (isSkipConfigured(globalCfg)) {
    const c = globalCfg as SkipConfig;
    return {
      config: {introEnd: Number(c.introEnd) || 0, outroStart: Number(c.outroStart) || 0,
        autoSkip: c.autoSkip !== false},
      scope: 'global',
    };
  }
  return {
    config: {introEnd: 0, outroStart: 0,
      autoSkip: globalCfg ? globalCfg.autoSkip !== false : DEFAULT_SKIP_CONFIG.autoSkip},
    scope: 'default',
  };
}

export function skipScopeLabel(scope: ScopedSkip['scope']): string {
  if (scope === 'file') return '本片';
  if (scope === 'global') return '全局默认';
  return '未设置';
}
