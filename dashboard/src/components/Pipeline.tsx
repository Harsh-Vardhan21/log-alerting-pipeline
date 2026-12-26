import { useState } from 'react';
import type { AlertEvent, Status } from './useEvents';

const SCALE_COMMAND = 'docker compose up -d --no-recreate --scale consumer=2';

const fmt = (n: number) => Math.round(n).toLocaleString('en-IN');
const perSecond = (n: number) => `${n < 10 ? n.toFixed(1) : Math.round(n)} per second`;

function Flow({ rate, alert = false }: { rate: number; alert?: boolean }) {
  // More dots, moving faster, when more is flowing
  const dots = rate <= 0.01 ? 0 : Math.min(6, 1 + Math.floor(Math.log2(1 + rate)));
  const seconds = rate > 20 ? 0.9 : rate > 2 ? 1.5 : 2.4;
  return (
    <div className={`flow ${alert ? 'flow-alert' : ''}`} aria-hidden="true">
      {Array.from({ length: dots }, (_, i) => (
        <i key={`${dots}-${i}`} style={{ animationDuration: `${seconds}s`, animationDelay: `${-(i * seconds) / dots}s` }} />
      ))}
    </div>
  );
}

export default function Pipeline({ status, rate, latest }: {
  status: Status;
  rate: { in: number; out: number };
  latest?: AlertEvent;
}) {
  const [copied, setCopied] = useState(false);
  const owner = (partition: number) => status.consumers.findIndex((c) => c.partitions.includes(partition));
  const fullBar = Math.max(100, ...status.partitions.map((p) => p.lag));

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(SCALE_COMMAND);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard blocked: the command can still be selected by hand */
    }
  };

  return (
    <section className="pipeline" aria-label="Pipeline">
      <div className="stage">
        <h2>App logs</h2>
        <p className="big">{fmt(status.total)}</p>
        <p className="note">{perSecond(rate.in)}</p>
      </div>

      <Flow rate={rate.in} />

      <div className="stage stage-kafka">
        <div className="stage-head">
          <h2>Kafka</h2>
          <p className="note"><b className={status.lag > 100 ? 'warn' : ''}>{fmt(status.lag)}</b> waiting</p>
        </div>
        <ul className="lanes">
          {status.partitions.map((p) => (
            <li key={p.id} className={`owner-${owner(p.id) % 4}`}>
              <span>Partition {p.id}</span>
              <span className="lane"><i style={{ width: `${(p.lag / fullBar) * 100}%` }} /></span>
              <span className="num">{fmt(p.lag)}</span>
            </li>
          ))}
        </ul>
      </div>

      <Flow rate={rate.out} />

      <div className="stage stage-consumers">
        <div className="stage-head">
          <h2>Consumers</h2>
          <p className="note">{perSecond(rate.out)}</p>
        </div>
        {status.consumers.length === 0 && <p className="note">None running. Logs are waiting safely in Kafka.</p>}
        <ul className="consumers">
          {status.consumers.map((c, i) => (
            <li key={c.id} className={`owner-${i % 4}`}>
              <b>Consumer {i + 1}</b>
              <span>{c.partitions.length ? `Partitions ${c.partitions.join(', ')}` : 'Idle, no partition left'}</span>
            </li>
          ))}
        </ul>
        {status.consumers.length === 1 && (
          <div className="scale">
            <p className="note">Add a second one from the terminal:</p>
            <button type="button" onClick={copy} title="Copy the command">
              <code>{SCALE_COMMAND}</code>
              <span aria-live="polite">{copied ? 'Copied' : 'Copy'}</span>
            </button>
          </div>
        )}
      </div>

      <Flow rate={latest && Date.now() - Date.parse(latest.time) < 5000 ? 3 : 0} alert />

      <div className="stage">
        <h2>Alerts</h2>
        <p className="big bad">{fmt(status.alerts)}</p>
        <p className="note">{latest ? latest.message : 'Nothing yet'}</p>
      </div>
    </section>
  );
}
