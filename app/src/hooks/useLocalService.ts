import {useCallback, useEffect, useState} from 'react';
import {PythonService, parseAddress} from '../native/PythonService';
import {api} from '../api';

/**
 * Controls the CloudSaver backend running inside the app process.
 * start() resolves to the base URL the app should talk to after launch.
 */
export function useLocalService() {
  const [address, setAddress] = useState('http://127.0.0.1:8790');
  const [status, setStatus] = useState('stopped');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    PythonService.status()
      .then((s: string) => setStatus((s || '').split('|')[0] || 'stopped'))
      .catch(() => {});
  }, []);

  const start = useCallback(async (): Promise<string | null> => {
    setBusy(true);
    setError('');
    try {
      const parsed = parseAddress(address);
      if (!parsed) {
        setError('地址格式不对，示例：http://127.0.0.1:8790');
        return null;
      }
      const res = await PythonService.start(parsed.host, parsed.port, api.token || '');
      if (res.startsWith('started') || res === 'already-running') {
        setStatus('running');
        return parsed.base;
      }
      setError(res);
      setStatus('error');
      return null;
    } catch (e: any) {
      setError(e.message || String(e));
      setStatus('error');
      return null;
    } finally {
      setBusy(false);
    }
  }, [address]);

  const stop = useCallback(async (): Promise<void> => {
    setBusy(true);
    setError('');
    try {
      await PythonService.stop();
      setStatus('stopped');
    } catch (e: any) {
      setError(e.message || String(e));
    } finally {
      setBusy(false);
    }
  }, []);

  return {address, setAddress, status, busy, error, start, stop};
}
