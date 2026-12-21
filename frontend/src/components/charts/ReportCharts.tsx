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
    <div
      style={{
        background: "var(--color-surface)",
        border: "1px solid var(--color-border)",
        borderRadius: "var(--radius-lg)",
        padding: "var(--space-4)",
        display: "flex",
        flexDirection: "column",
        gap: "var(--space-3)",
        minWidth: 0,
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "var(--space-3)", flexWrap: "wrap" }}>
        <div>
          <h3 style={{ margin: 0, fontSize: "var(--text-sm)", fontWeight: 600, color: "var(--color-text)" }}>{title}</h3>
          {subtitle && (
            <p style={{ margin: "2px 0 0", fontSize: "var(--text-xs)", color: "var(--color-text-muted)" }}>{subtitle}</p>
          )}
        </div>
        {legend}
      </div>
      {isEmpty ? (
        <div
          style={{
            minHeight: 160,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            fontSize: "var(--text-sm)",
            color: "var(--color-text-muted)",
            background: "var(--color-surface-muted)",
            borderRadius: "var(--radius-md)",
            textAlign: "center",
            padding: "var(--space-4)",
          }}
        >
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
        <div style={{ display: "flex", gap: "var(--space-3)", fontSize: "var(--text-xs)", color: "var(--color-text-secondary)" }}>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <span style={{ width: 10, height: 10, borderRadius: 2, background: "var(--color-success)" }} />
            Incoming
          </span>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <span style={{ width: 10, height: 10, borderRadius: 2, background: "var(--color-danger)" }} />
            Outgoing
          </span>
        </div>
      }
    >
      <div style={{ position: "relative", width: "100%", overflowX: "auto" }}>
        <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={title} style={{ width: "100%", minWidth: 320, height: "auto", display: "block" }}>
          {[0, 0.5, 1].map((t) => {
            const y = padT + plotH * (1 - t);
            return (
              <g key={t}>
                <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="var(--color-border-subtle)" strokeWidth="1" />
                <text x={padL - 6} y={y + 4} textAnchor="end" fontSize="10" fill="var(--color-text-muted)">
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
            const showLabel = data.length <= 10 || idx % Math.ceil(data.length / 8) === 0 || idx === data.length - 1;
            return (
              <g
                key={pt.period}
                onMouseEnter={() => setHovered(idx)}
                onMouseLeave={() => setHovered(null)}
                style={{ cursor: "pointer" }}
              >
                <rect x={padL + idx * slotW} y={padT} width={slotW} height={plotH} fill={hovered === idx ? "var(--color-surface-muted)" : "transparent"} />
                <rect x={cx - barW - 1} y={padT + plotH - incH} width={barW} height={Math.max(0, incH)} rx="2" fill="var(--color-success)" />
                <rect x={cx + 1} y={padT + plotH - outH} width={barW} height={Math.max(0, outH)} rx="2" fill="var(--color-danger)" />
                {showLabel && (
                  <text x={cx} y={height - 10} textAnchor="middle" fontSize="10" fill="var(--color-text-muted)">
                    {pt.period.length > 7 ? pt.period.slice(5) : pt.period}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
        {hovered !== null && data[hovered] && (
          <div
            style={{
              position: "absolute",
              top: 6,
              right: 8,
              background: "var(--color-surface)",
              border: "1px solid var(--color-border)",
              borderRadius: "var(--radius-md)",
              padding: "6px 10px",
              fontSize: "var(--text-xs)",
              boxShadow: "var(--shadow-sm)",
              pointerEvents: "none",
            }}
          >
            <div style={{ fontWeight: 600, color: "var(--color-text)" }}>{data[hovered].period}</div>
            <div style={{ color: "var(--color-success)" }}>In: {Number(data[hovered].incoming_qty).toLocaleString()}</div>
            <div style={{ color: "var(--color-danger)" }}>Out: {Number(data[hovered].outgoing_qty).toLocaleString()}</div>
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
      <div style={{ position: "relative", width: "100%", overflowX: "auto" }}>
        <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={title} style={{ width: "100%", minWidth: 300, height: "auto", display: "block" }}>
          {[0, 0.5, 1].map((t) => {
            const y = padT + plotH * (1 - t);
            return (
              <g key={t}>
                <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="var(--color-border-subtle)" strokeWidth="1" />
                <text x={padL - 6} y={y + 4} textAnchor="end" fontSize="10" fill="var(--color-text-muted)">
                  {fmtShort(maxVal * t)}
                </text>
              </g>
            );
          })}
          {data.map((pt, idx) => {
            const v = values[idx];
            const barH = (v / maxVal) * plotH;
            const cx = padL + idx * slotW + slotW / 2;
            const showLabel = data.length <= 10 || idx % Math.ceil(data.length / 8) === 0 || idx === data.length - 1;
            return (
              <g
                key={pt.period}
                onMouseEnter={() => setHovered(idx)}
                onMouseLeave={() => setHovered(null)}
                style={{ cursor: "pointer" }}
              >
                <rect x={padL + idx * slotW} y={padT} width={slotW} height={plotH} fill={hovered === idx ? "var(--color-surface-muted)" : "transparent"} />
                <rect x={cx - barW / 2} y={padT + plotH - barH} width={barW} height={Math.max(0, barH)} rx="3" fill={color} />
                {showLabel && (
                  <text x={cx} y={height - 10} textAnchor="middle" fontSize="10" fill="var(--color-text-muted)">
                    {pt.period.length > 7 ? pt.period.slice(5) : pt.period}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
        {hovered !== null && data[hovered] && (
          <div
            style={{
              position: "absolute",
              top: 6,
              right: 8,
              background: "var(--color-surface)",
              border: "1px solid var(--color-border)",
              borderRadius: "var(--radius-md)",
              padding: "6px 10px",
              fontSize: "var(--text-xs)",
              boxShadow: "var(--shadow-sm)",
              pointerEvents: "none",
            }}
          >
            <div style={{ fontWeight: 600, color: "var(--color-text)" }}>{data[hovered].period}</div>
            <div style={{ color: "var(--color-text-secondary)" }}>
              {metricLabel}: {values[hovered].toLocaleString()}
            </div>
            <div style={{ color: "var(--color-text-muted)" }}>Orders: {data[hovered].order_count}</div>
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
      <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-3)" }}>
        {items.map((item) => {
          const pct = Math.min(100, Math.max(2, (item.value / maxVal) * 100));
          return (
            <div key={`${item.label}-${item.sublabel || ""}`} style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <div style={{ display: "flex", justifyContent: "space-between", gap: "var(--space-2)", fontSize: "var(--text-xs)" }}>
                <span style={{ color: "var(--color-text)", fontWeight: 500, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {item.label}
                  {item.sublabel && <span style={{ color: "var(--color-text-muted)", fontWeight: 400 }}> ({item.sublabel})</span>}
                </span>
                <span style={{ color: "var(--color-text-secondary)", fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" }}>
                  {item.displayValue}
                </span>
              </div>
              <div style={{ height: 8, background: "var(--color-surface-muted)", borderRadius: 999, overflow: "hidden" }}>
                <div style={{ width: `${item.value > 0 ? pct : 0}%`, height: "100%", background: color, borderRadius: 999 }} />
              </div>
            </div>
          );
        })}
      </div>
    </ChartShell>
  );
}
