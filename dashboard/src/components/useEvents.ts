import { useEffect, useRef, useState } from 'react';

export type Level = 'INFO' | 'WARNING' | 'ERROR' | 'CRITICAL';

export interface LogEvent {
  id: string;
  time: string;
  level: Level;
  message: string;
  source: string;
}

export interface AlertEvent extends LogEvent {
  email: 'off' | 'not_configured' | 'cooldown' | 'sent' | 'failed';
}

export interface Status {
  ready: boolean;
  total: number;
  processed: number;
  lag: number;
  alerts: number;
  partitions: { id: number; total: number; processed: number; lag: number }[];
  consumers: { id: string; partitions: number[] }[];
  email: { enabled: boolean; configured: boolean };
  grafana: { firing: boolean; title: string; since: string | null };
}

const EMPTY: Status = {
  ready: false, total: 0, processed: 0, lag: 0, alerts: 0, partitions: [], consumers: [],
  email: { enabled: false, configured: false },
  grafana: { firing: false, title: '', since: null },
};

// Newest first, without repeats after a reconnect
function merge<T extends { id: string }>(old: T[], fresh: T[], max: number): T[] {
  if (fresh.length === 0) return old;
  const seen = new Set(old.map((e) => e.id));
  const added = fresh.filter((e) => !seen.has(e.id)).reverse();
  return added.length ? [...added, ...old].slice(0, max) : old;
}

export function useEvents() {
  const [connected, setConnected] = useState(false);
  const [status, setStatus] = useState<Status>(EMPTY);
  const [logs, setLogs] = useState<LogEvent[]>([]);
  const [alerts, setAlerts] = useState<AlertEvent[]>([]);
  const [rate, setRate] = useState({ in: 0, out: 0 });
  const samples = useRef<{ t: number; total: number; processed: number }[]>([]);

  useEffect(() => {
    let source: EventSource;
    let retry: ReturnType<typeof setTimeout>;

    const open = () => {
      source = new EventSource('/backend/events');
      source.onmessage = (e) => {
        const data = JSON.parse(e.data) as { logs: LogEvent[]; alerts: AlertEvent[]; status: Status };
        setConnected(true);
        setStatus(data.status);
        setLogs((old) => merge(old, data.logs, 200));
        setAlerts((old) => merge(old, data.alerts, 60));

        if (!data.status.ready) return;
        const { total, processed } = data.status;
        const t = Date.now();
        const list = samples.current;
        if (list.length && total < list[list.length - 1].total) list.length = 0;
        list.push({ t, total, processed });
        while (list.length > 2 && t - list[0].t > 5000) list.shift();
        const seconds = (t - list[0].t) / 1000;
        if (seconds >= 1) {
          setRate({ in: (total - list[0].total) / seconds, out: (processed - list[0].processed) / seconds });
        }
      };
      source.onerror = () => {
        setConnected(false);
        source.close();
        retry = setTimeout(open, 2000);
      };
    };

    open();
    return () => {
      clearTimeout(retry);
      source.close();
    };
  }, []);

  return { connected, status, logs, alerts, rate };
}
