// castLogic.ts —— F22 投屏骨架的纯逻辑（设备去重、状态文案、失败分类）
export interface CastDevice {
  id: string;
  name: string;
  type: string;
  address: string;
  meta: string;
}

export type CastPhase =
  | 'idle' | 'scanning' | 'found' | 'empty' | 'permission' | 'timeout'
  | 'connecting' | 'connected';

export function dedupeDevices(rows?: any[] | null): CastDevice[] {
  const seen = new Set<string>();
  const out: CastDevice[] = [];
  for (const r of rows || []) {
    if (!r || typeof r !== 'object') continue;
    const d: CastDevice = {
      id: String(r.id || r.address || r.name || ''),
      name: String(r.name || 'DLNA 设备'),
      type: String(r.type || 'DLNA'),
      address: String(r.address || ''),
      meta: String(r.meta || 'DLNA'),
    };
    if (!d.id || seen.has(d.id)) continue;
    seen.add(d.id);
    out.push(d);
  }
  return out;
}

export function castStatusText(phase: CastPhase, count = 0): string {
  switch (phase) {
    case 'scanning': return '扫描中…';
    case 'found': return '发现 ' + count + ' 台设备';
    case 'empty': return '未发现设备';
    case 'permission': return '权限未授予';
    case 'timeout': return '发现超时';
    case 'connecting': return '连接中…';
    case 'connected': return '已连接（骨架，不推流）';
    default: return '待扫描';
  }
}

export function castFailurePhase(err: any): CastPhase {
  const msg = String(err?.message || err || '').toLowerCase();
  if (msg.includes('permission') || msg.includes('denied') || msg.includes('security')) return 'permission';
  if (msg.includes('timeout') || msg.includes('timed out') || msg.includes('socket')) return 'timeout';
  return 'empty';
}
