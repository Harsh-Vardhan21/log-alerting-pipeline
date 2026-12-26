'use client';

import { useState } from 'react';
import Pipeline from './Pipeline';
import { useEvents, type AlertEvent, type Level } from './useEvents';

const LEVELS: Level[] = ['INFO', 'WARNING', 'ERROR', 'CRITICAL'];
const LABEL: Record<Level, string> = { INFO: 'Info', WARNING: 'Warning', ERROR: 'Error', CRITICAL: 'Critical' };
const EMAIL: Record<AlertEvent['email'], string> = {
  off: 'Email off',
  not_configured: 'Email not set up',
  cooldown: 'Email skipped, one just went out',
  sent: 'Email sent',
  failed: 'Email failed',
};
const PANELS = [
  { id: 1, title: 'Consumer lag' },
  { id: 2, title: 'Logs processed per second' },
  { id: 3, title: 'Errors in the last minute' },
];

const clock = (iso: string) => new Date(iso).toLocaleTimeString('en-GB');

async function post(path: string, body: object) {
  const res = await fetch(`/backend/${path}`, { method: 'POST', body: JSON.stringify(body) });
  if (!res.ok) throw new Error(path);
}

export default function Dashboard({ grafanaUrl }: { grafanaUrl: string }) {
  const { connected, status, logs, alerts, rate } = useEvents();
  const [level, setLevel] = useState<Level>('ERROR');
  const [count, setCount] = useState(3000);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [show, setShow] = useState<Level | 'ALL'>('ALL');
  const [frozen, setFrozen] = useState<typeof logs | null>(null);

  const live = connected && status.ready;
  const visible = (frozen ?? logs).filter((l) => show === 'ALL' || l.level === show).slice(0, 100);

  const act = async (name: string, path: string, body: object) => {
    setBusy(name);
    setError('');
    try {
      await post(path, body);
    } catch {
      setError('That did not work. Check that the API and Kafka containers are running.');
    } finally {
      setBusy('');
    }
  };

  return (
    <main>
      <header>
        <h1>Log alerting pipeline</h1>
        <p className={`state ${live ? 'on' : ''}`} role="status">
          {live ? 'Live' : connected ? 'Waiting for Kafka' : 'Connecting'}
        </p>
      </header>

      {status.grafana.firing && (
        <div className="firing" role="alert">
          <b>Grafana alert: {status.grafana.title}</b>
          {status.grafana.since && <span>Since {clock(status.grafana.since)}</span>}
        </div>
      )}

      <Pipeline status={status} rate={rate} latest={alerts[0]} />

      <section className="controls" aria-label="Controls">
        <div className="control">
          <h2>Send one log</h2>
          <div className="row">
            <select value={level} onChange={(e) => setLevel(e.target.value as Level)} aria-label="Log level">
              {LEVELS.map((l) => <option key={l} value={l}>{LABEL[l]}</option>)}
            </select>
            <button type="button" className="primary" disabled={!live || busy === 'trigger'}
              onClick={() => act('trigger', 'trigger', { level })}>
              Trigger {LABEL[level].toLowerCase()}
            </button>
          </div>
        </div>

        <div className="control">
          <h2>Overload the consumer</h2>
          <div className="row">
            <select value={count} onChange={(e) => setCount(Number(e.target.value))} aria-label="Number of logs">
              {[1000, 3000, 10000].map((n) => <option key={n} value={n}>{n.toLocaleString('en-IN')} logs</option>)}
            </select>
            <button type="button" disabled={!live || busy === 'flood'} onClick={() => act('flood', 'flood', { count })}>
              {busy === 'flood' ? 'Sending' : 'Flood logs'}
            </button>
          </div>
        </div>

        <div className="control">
          <h2>Email alerts</h2>
          <div className="row">
            <button type="button" role="switch" aria-checked={status.email.enabled} aria-label="Email alerts"
              className="switch" disabled={!live || busy === 'email'}
              onClick={() => act('email', 'email', { enabled: !status.email.enabled })}><i /></button>
            <p className="note">
              {!status.email.enabled ? 'Off. Alerts only show here.'
                : status.email.configured ? 'On. At most one email a minute.'
                  : 'On, but no Gmail account is set in .env.'}
            </p>
          </div>
        </div>
        {error && <p className="error" role="alert">{error}</p>}
      </section>

      <div className="columns">
        <section className="panel">
          <div className="panel-head">
            <h2>Live logs</h2>
            <div className="row">
              <select value={show} onChange={(e) => setShow(e.target.value as Level | 'ALL')} aria-label="Show level">
                <option value="ALL">All levels</option>
                {LEVELS.map((l) => <option key={l} value={l}>{LABEL[l]}</option>)}
              </select>
              <button type="button" onClick={() => setFrozen(frozen ? null : logs)}>{frozen ? 'Resume' : 'Pause'}</button>
            </div>
          </div>
          <ol className="list mono" tabIndex={0} aria-label="Log lines">
            {visible.length === 0 && <li className="empty">No logs to show yet.</li>}
            {visible.map((l) => (
              <li key={l.id} className={`log ${l.level}`}>
                <time>{clock(l.time)}</time>
                <b>{l.level}</b>
                <span>{l.message}</span>
                {l.source === 'you' && <em>you</em>}
              </li>
            ))}
          </ol>
        </section>

        <section className="panel">
          <div className="panel-head"><h2>Alerts</h2></div>
          <ol className="list" tabIndex={0} aria-label="Alerts">
            {alerts.length === 0 && <li className="empty">No alerts yet. Trigger an error to see one arrive.</li>}
            {alerts.map((a) => (
              <li key={a.id} className={`alert ${a.level}`}>
                <b>{a.message}</b>
                <span>{LABEL[a.level]} at {clock(a.time)}</span>
                <span className={a.email === 'failed' ? 'bad' : a.email === 'sent' ? 'good' : ''}>{EMAIL[a.email]}</span>
              </li>
            ))}
          </ol>
        </section>
      </div>

      <section>
        <div className="panel-head">
          <h2>Grafana</h2>
          <a href={`${grafanaUrl}/d/log-pipeline`} target="_blank" rel="noreferrer">Open the full dashboard</a>
        </div>
        <div className="grafana">
          {PANELS.map((p) => (
            <iframe key={p.id} title={p.title} loading="lazy"
              src={`${grafanaUrl}/d-solo/log-pipeline/log-pipeline?orgId=1&panelId=${p.id}&from=now-10m&to=now&refresh=5s&theme=dark`} />
          ))}
        </div>
      </section>
    </main>
  );
}
