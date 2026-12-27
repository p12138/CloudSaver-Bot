// skipLogic.ts —— F06 跳过片头片尾 · 纯逻辑层(可单测, 与播放内核解耦)
// 区间定义: 片头 [0, introEnd) · 片尾 (outroStart, duration]
// introEnd <= 0 视为未设置; outroStart <= 0 或 >= duration 视为未设置。

export interface SkipConfig {
  introEnd: number; // 片头结束时间(秒), 0 = 未设置
  outroStart: number; // 片尾开始时间(秒), 0 = 未设置
  autoSkip: boolean; // 自动跳过开关
}

export const DEFAULT_SKIP_CONFIG: SkipConfig = {introEnd: 0, outroStart: 0, autoSkip: true};

export function hasIntro(cfg: SkipConfig): boolean {
  return cfg.introEnd > 0;
}

export function hasOutro(cfg: SkipConfig, duration: number): boolean {
  return cfg.outroStart > 0 && duration > 0 && cfg.outroStart < duration;
}

export function inIntro(time: number, cfg: SkipConfig): boolean {
  return hasIntro(cfg) && time >= 0 && time < cfg.introEnd;
}

export function inOutro(time: number, cfg: SkipConfig, duration: number): boolean {
  return hasOutro(cfg, duration) && time > cfg.outroStart && time <= duration;
}

// 自动跳过目标: 片尾优先(同时命中时临近结束更重要); 返回 null 表示不需要跳。
export function autoSkipTarget(time: number, cfg: SkipConfig, duration: number): number | null {
  if (!cfg.autoSkip) {
    return null;
  }
  if (inOutro(time, cfg, duration)) {
    return duration;
  }
  if (inIntro(time, cfg)) {
    return cfg.introEnd;
  }
  return null;
}

export function clampTime(t: number, duration: number): number {
  if (!isFinite(t)) {
    return 0;
  }
  return Math.min(Math.max(t, 0), Math.max(duration, 0));
}
