import { useState } from "react";
import type { TimeSeriesPoint } from "../../types/reports";

interface ChartShellProps {
  title: string;
  subtitle?: string;
  emptyText?: string;
  isEmpty: boolean;
  children: React.ReactNode;
  legend?: React.ReactNode;
}

function ChartShell({ title, subtitle, emptyText = "No data available for the selected filters.", isEmpty, children, legend }: ChartShellProps) {
  return (
    <div className="sp-chart sp-card-surface">
      <div className="sp-chart-heading">
        <div>
          <h3 className="sp-card-title">{title}</h3>
          {subtitle && (
            <p className="sp-card-desc">{subtitle}</p>
          )}
        </div>
        {legend}
      </div>
      {isEmpty ? (
        <div className="sp-chart-empty">
          {emptyText}
        </div>
      ) : (
        children
      )}
    </div>
  );
}

function fmtShort(val: number): string {
  if (val >= 1_000_000) return `${(val / 1_000_000).toFixed(1)}M`;
  if (val >= 1_000) return `${(val / 1_000).toFixed(1)}k`;
  if (Number.isInteger(val)) return String(val);
  return val.toFixed(1);
}

function fmtPeriod(period: string): string {
  return period.length > 7 ? period.slice(5) : period;
}

/** The last period is always labelled. The label before it is left out when the two would collide. */
function isPeriodLabelled(data: TimeSeriesPoint[], idx: number, slotW: number): boolean {
  if (data.length <= 10) return true;
  const slotsToLast = data.length - 1 - idx;
  if (slotsToLast === 0) return true;
  const step = Math.ceil(data.length / 8);
  if (idx % step !== 0) return false;
  // 12 units per character is the widest the labels get, on phones
  const labelW = fmtPeriod(data[data.length - 1].period).length * 12;
  return slotsToLast >= step || slotsToLast * slotW >= labelW;
}

export function MovementTrendChart({
  title,
  subtitle,
  data,
}: {
  title: string;
  subtitle?: string;
  data: TimeSeriesPoint[];
}) {
  const [hovered, setHovered] = useState<number | null>(null);
  const maxVal = Math.max(
    1,
    ...data.flatMap((d) => [Number(d.incoming_qty || 0), Number(d.outgoing_qty || 0)])
  );
  const width = 620;
  const height = 210;
  const padL = 44;
  const padR = 12;
  const padT = 16;
  const padB = 34;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const slotW = data.length > 0 ? plotW / data.length : plotW;
  const barW = Math.min(18, Math.max(4, slotW * 0.34));

  return (
    <ChartShell
      title={title}
      subtitle={subtitle}
      isEmpty={data.length === 0}
      legend={
        <div className="sp-chart-legend">
          <span>
            <span className="sp-chart-key is-incoming" />
            Incoming
          </span>
          <span>
            <span className="sp-chart-key is-outgoing" />
            Outgoing
          </span>
        </div>
      }
    >
      <div className="sp-chart-plot">
        <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={title}>
          {[0, 0.5, 1].map((t) => {
            const y = padT + plotH * (1 - t);
            return (
              <g key={t}>
                <line x1={padL} y1={y} x2={width - padR} y2={y} className={t === 0 ? "sp-chart-axis" : "sp-chart-grid"} />
                <text x={padL - 6} y={y + 4} textAnchor="end">
                  {fmtShort(maxVal * t)}
                </text>
              </g>
            );
          })}
          {data.map((pt, idx) => {
            const inc = Number(pt.incoming_qty || 0);
            const out = Number(pt.outgoing_qty || 0);
            const incH = (inc / maxVal) * plotH;
            const outH = (out / maxVal) * plotH;
            const cx = padL + idx * slotW + slotW / 2;
            const showLabel = isPeriodLabelled(data, idx, slotW);
            return (
              <g
                key={pt.period}
                onMouseEnter={() => setHovered(idx)}
                onMouseLeave={() => setHovered(null)}
                className="sp-chart-slot"
              >
                <rect x={padL + idx * slotW} y={padT} width={slotW} height={plotH} fill={hovered === idx ? "var(--color-surface-muted)" : "transparent"} />
                <rect x={cx - barW - 1} y={padT + plotH - incH} width={barW} height={Math.max(0, incH)} className="sp-chart-bar-in" />
                <rect x={cx + 1} y={padT + plotH - outH} width={barW} height={Math.max(0, outH)} className="sp-chart-bar-out" />
                {showLabel && (
                  <text x={cx} y={height - 10} textAnchor="middle">
                    {fmtPeriod(pt.period)}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
        {hovered !== null && data[hovered] && (
          <div className="sp-chart-tip">
            <div className="sp-chart-tip-title">{data[hovered].period}</div>
            <div>In: {Number(data[hovered].incoming_qty).toLocaleString()}</div>
            <div>Out: {Number(data[hovered].outgoing_qty).toLocaleString()}</div>
          </div>
        )}
      </div>
    </ChartShell>
  );
}

export function ActivityBarChart({
  title,
  subtitle,
  data,
  metric = "quantity",
  color = "var(--color-primary)",
  metricLabel = "Quantity",
}: {
  title: string;
  subtitle?: string;
  data: TimeSeriesPoint[];
  metric?: "quantity" | "order_count";
  color?: string;
  metricLabel?: string;
}) {
  const [hovered, setHovered] = useState<number | null>(null);
  const values = data.map((d) => (metric === "order_count" ? d.order_count : Number(d.quantity || 0)));
  const maxVal = Math.max(1, ...values);
  const width = 560;
  const height = 195;
  const padL = 44;
  const padR = 12;
  const padT = 16;
  const padB = 34;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const slotW = data.length > 0 ? plotW / data.length : plotW;
  const barW = Math.min(28, Math.max(6, slotW * 0.56));

  return (
    <ChartShell title={title} subtitle={subtitle} isEmpty={data.length === 0}>
      <div className="sp-chart-plot">
        <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={title}>
          {[0, 0.5, 1].map((t) => {
            const y = padT + plotH * (1 - t);
            return (
              <g key={t}>
                <line x1={padL} y1={y} x2={width - padR} y2={y} className={t === 0 ? "sp-chart-axis" : "sp-chart-grid"} />
                <text x={padL - 6} y={y + 4} textAnchor="end">
                  {fmtShort(maxVal * t)}
                </text>
              </g>
            );
          })}
          {data.map((pt, idx) => {
            const v = values[idx];
            const barH = (v / maxVal) * plotH;
            const cx = padL + idx * slotW + slotW / 2;
            const showLabel = isPeriodLabelled(data, idx, slotW);
            return (
              <g
                key={pt.period}
                onMouseEnter={() => setHovered(idx)}
                onMouseLeave={() => setHovered(null)}
                className="sp-chart-slot"
              >
                <rect x={padL + idx * slotW} y={padT} width={slotW} height={plotH} fill={hovered === idx ? "var(--color-surface-muted)" : "transparent"} />
                <rect x={cx - barW / 2} y={padT + plotH - barH} width={barW} height={Math.max(0, barH)} fill={color} />
                {showLabel && (
                  <text x={cx} y={height - 10} textAnchor="middle">
                    {fmtPeriod(pt.period)}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
        {hovered !== null && data[hovered] && (
          <div className="sp-chart-tip">
            <div className="sp-chart-tip-title">{data[hovered].period}</div>
            <div>
              {metricLabel}: {values[hovered].toLocaleString()}
            </div>
            <div>Orders: {data[hovered].order_count}</div>
          </div>
        )}
      </div>
    </ChartShell>
  );
}

export interface HorizontalBarItem {
  label: string;
  sublabel?: string;
  value: number;
  displayValue: string;
}

export function HorizontalBarChart({
  title,
  subtitle,
  items,
  color = "var(--color-primary)",
  emptyText,
}: {
  title: string;
  subtitle?: string;
  items: HorizontalBarItem[];
  color?: string;
  emptyText?: string;
}) {
  const maxVal = Math.max(1, ...items.map((i) => i.value));
  return (
    <ChartShell title={title} subtitle={subtitle} isEmpty={items.length === 0} emptyText={emptyText}>
      <div className="sp-bar-list">
        {items.map((item) => {
          const pct = Math.min(100, Math.max(2, (item.value / maxVal) * 100));
          return (
            <div key={`${item.label}-${item.sublabel || ""}`}>
              <div className="sp-bar-label">
                <span>
                  {item.label}
                  {item.sublabel && <span className="sp-bar-code"> ({item.sublabel})</span>}
                </span>
                <span className="sp-bar-value">
                  {item.displayValue}
                </span>
              </div>
              <div className="sp-bar-track">
                <div style={{ width: `${item.value > 0 ? pct : 0}%`, background: color }} />
              </div>
            </div>
          );
        })}
      </div>
    </ChartShell>
  );
}
