export class ApiError extends Error {
  kind: string;
  status: number | null;

  constructor(message: string, kind = 'api', status: number | null = null) {
    super(message);
    this.name = 'ApiError';
    this.kind = kind;
    this.status = status;
  }
}

type Pending = { resolve: (value: any) => void; reject: (reason: any) => void };

const pending = new Map<number, Pending>();
let seq = 0;

declare global {
  interface Window {
    __hubliteResolve?: (id: number, ok: boolean, payload: any) => void;
    webkit?: { messageHandlers?: { hublite?: { postMessage: (message: any) => void } } };
  }
}

export function installBridge(): void {
  window.__hubliteResolve = (id: number, ok: boolean, payload: any) => {
    const waiter = pending.get(id);
    if (!waiter) return;
    pending.delete(id);
    if (ok) waiter.resolve(payload);
    else waiter.reject(new ApiError(payload?.message || 'Request failed.', payload?.kind || 'api', payload?.status ?? null));
  };
}

export function call<T = any>(method: string, params: Record<string, any> = {}): Promise<T> {
  const handler = window.webkit?.messageHandlers?.hublite;
  if (!handler) {
    return Promise.reject(new ApiError('HubLite bridge is not available. Launch the desktop app with ./run.sh.', 'bridge'));
  }
  const id = ++seq;
  return new Promise<T>((resolve, reject) => {
    pending.set(id, { resolve, reject });
    try {
      handler.postMessage({ id, method, params });
    } catch (err) {
      pending.delete(id);
      reject(new ApiError(err instanceof Error ? err.message : 'Bridge send failed.', 'bridge'));
    }
  });
}

export function errText(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error) return err.message;
  return String(err ?? 'Something went wrong.');
}

export function logToHost(message: string): void {
  call('app.log', { message }).catch(() => {});
}

export function openExternal(url: string): void {
  call('app.open_external', { url }).catch(() => {});
}
