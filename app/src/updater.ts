// updater.ts —— App 在线更新：查 Gitee Release 最新版本 + 系统安装器安装
// 更新源：Gitee ppp12138/cloud-saver-bot 的 releases/latest（匿名可读）。
// 下载交给原生 DownloadManager（大文件不经过 JS bridge），本文件负责查询/触发/轮询。
import {NativeModules, Platform} from 'react-native';

const GITEE_API = 'https://gitee.com/api/v5/repos/ppp12138/cloud-saver-bot/releases/latest';
const LOCAL_VERSION = '0.3.24'; // 与 build.gradle versionName 保持一致
const Native = (NativeModules as any).AppUpdater;

export interface UpdateInfo {
  version: string;
  apkUrl: string;
  notes: string;
  hasUpdate: boolean;
}

/** 版本号比较：a>b 返回 1，a<b 返回 -1，相等 0。支持 0.3.23 / v0.3.23。 */
export function compareVersion(a: string, b: string): number {
  const pa = String(a || '').replace(/^v/i, '').split('.').map(x => parseInt(x, 10) || 0);
  const pb = String(b || '').replace(/^v/i, '').split('.').map(x => parseInt(x, 10) || 0);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const d = (pa[i] || 0) - (pb[i] || 0);
    if (d !== 0) return d > 0 ? 1 : -1;
  }
  return 0;
}

/** 查询 Gitee 最新 Release，找出 APK 附件直链，与本地版本比较。 */
export async function checkUpdate(): Promise<UpdateInfo> {
  const res = await fetch(GITEE_API, {headers: {Accept: 'application/json'}});
  if (!res.ok) throw new Error('检查更新失败：HTTP ' + res.status);
  const d: any = await res.json();
  const version = String(d.tag_name || '').replace(/^v/i, '');
  const assets: any[] = Array.isArray(d.assets) ? d.assets : [];
  const apk = assets.find((a: any) => String(a.name || '').toLowerCase().endsWith('.apk'));
  const apkUrl = String(apk?.browser_download_url || '');
  if (!version || !apkUrl) throw new Error('未找到可用的更新包');
  return {
    version,
    apkUrl,
    notes: String(d.body || d.name || ''),
    hasUpdate: compareVersion(version, LOCAL_VERSION) > 0,
  };
}

export interface DownloadProgress {
  state: 'downloading' | 'done' | 'failed' | 'pending' | 'idle';
  progress: number; // 0..100
  localPath?: string;
  message?: string;
}

/** 启动下载（原生 DownloadManager），返回 downloadId 用于轮询。 */
export function startDownload(url: string, fileName: string): Promise<string> {
  if (Platform.OS !== 'android' || !Native) return Promise.reject(new Error('当前平台不支持在线更新'));
  return Native.startDownload(url, fileName);
}

/** 查询下载状态；done 时返回 localPath。 */
export function queryDownload(id: string): Promise<DownloadProgress> {
  if (!Native) return Promise.reject(new Error('更新模块不可用'));
  return Native.queryDownload(String(id));
}

/** 调起系统安装器安装本地 APK。 */
export function installApk(path: string): Promise<boolean> {
  if (!Native) return Promise.reject(new Error('更新模块不可用'));
  return Native.installApk(path);
}
