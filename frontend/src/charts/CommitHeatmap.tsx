import { useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { HeatmapCell } from "../types/api";

interface CommitHeatmapProps {
  cells: HeatmapCell[];
}

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const HOURS = Array.from({ length: 24 }, (_, i) => i);

function cellColor(count: number, maxCount: number): string {
  if (count === 0 || maxCount === 0) return "#EFECE4";
  const ratio = count / maxCount;
  if (ratio <= 0.25) return "#F4D1C8";
  if (ratio <= 0.5) return "#E59482";
  if (ratio <= 0.75) return "#C8432B";
  return "#8B2413";
}

export function CommitHeatmap({ cells }: CommitHeatmapProps) {
  const [hovered, setHovered] = useState<HeatmapCell | null>(null);

  const { gridMap, maxCount, hourlyTotals, peakCell } = useMemo(() => {
    const map = new Map<string, HeatmapCell>();
    let max = 0;
    let peak: HeatmapCell | null = null;
    const byHour = Array.from({ length: 24 }, (_, hour) => ({
      hour: `${String(hour).padStart(2, "0")}`,
      commits: 0,
    }));

    for (const cell of cells) {
      map.set(`${cell.weekday}-${cell.hour}`, cell);
      if (cell.count > max) {
        max = cell.count;
        peak = cell;
      }
      if (cell.hour >= 0 && cell.hour < 24) {
        byHour[cell.hour].commits += cell.count;
      }
    }

    return { gridMap: map, maxCount: max, hourlyTotals: byHour, peakCell: peak };
  }, [cells]);

  return (
    <div className="rounded border border-hairline bg-surface p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h2 className="font-serif text-lg font-semibold text-ink">
            Commit Timing Heatmap
          </h2>
          <p className="font-mono text-[11px] text-ink-muted">
            Weekday × author local hour (shaded 22:00–04:59 = late-night window)
          </p>
        </div>
        <div className="font-mono text-[11px] text-ink-muted">
          {hovered ? (
            <span className="rounded border border-hairline bg-paper px-2 py-1 text-ink">
              {hovered.weekday_label} {String(hovered.hour).padStart(2, "0")}:00–
              {String(hovered.hour).padStart(2, "0")}:59 ·{" "}
              <strong>{hovered.count}</strong> commits
            </span>
          ) : peakCell && peakCell.count > 0 ? (
            <span>
              Peak: {peakCell.weekday_label} {String(peakCell.hour).padStart(2, "0")}:00 (
              {peakCell.count})
            </span>
          ) : (
            <span>No commits recorded</span>
          )}
        </div>
      </div>

      <div className="mt-4 overflow-x-auto">
        <div className="min-w-[600px]">
          <div className="mb-1 grid grid-cols-[40px_repeat(24,minmax(0,1fr))] gap-1 font-mono text-[10px] text-ink-muted">
            <span />
            {HOURS.map((hour) => (
              <span
                key={hour}
                className={`text-center ${
                  hour >= 22 || hour <= 4 ? "font-semibold text-rust" : ""
                }`}
              >
                {hour % 3 === 0 ? String(hour).padStart(2, "0") : ""}
              </span>
            ))}
          </div>

          <div className="space-y-1">
            {WEEKDAYS.map((dayLabel, weekday) => (
              <div
                key={dayLabel}
                className="grid grid-cols-[40px_repeat(24,minmax(0,1fr))] items-center gap-1"
              >
                <span className="font-mono text-[11px] text-ink-muted">{dayLabel}</span>
                {HOURS.map((hour) => {
                  const cell = gridMap.get(`${weekday}-${hour}`) ?? {
                    weekday,
                    weekday_label: dayLabel,
                    hour,
                    count: 0,
                  };
                  return (
                    <div
                      key={hour}
                      onMouseEnter={() => setHovered(cell)}
                      onMouseLeave={() => setHovered(null)}
                      style={{ backgroundColor: cellColor(cell.count, maxCount) }}
                      title={`${dayLabel} ${String(hour).padStart(2, "0")}:00 — ${cell.count} commits`}
                      className="h-5 rounded-[2px] border border-black/5 transition-transform hover:scale-110 hover:border-ink"
                    />
                  );
                })}
              </div>
            ))}
          </div>

          <div className="mt-3 flex items-center justify-end gap-1.5 font-mono text-[10px] text-ink-muted">
            <span>Less</span>
            {["#EFECE4", "#F4D1C8", "#E59482", "#C8432B", "#8B2413"].map((bg) => (
              <span
                key={bg}
                style={{ backgroundColor: bg }}
                className="inline-block h-3 w-3 rounded-[2px] border border-black/10"
              />
            ))}
            <span>More</span>
          </div>
        </div>
      </div>

      <div className="mt-5 border-t border-hairline pt-4">
        <p className="mb-2 font-mono text-[11px] uppercase tracking-wider text-ink-muted">
          24-Hour Distribution
        </p>
        <div className="h-32 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={hourlyTotals} margin={{ top: 4, right: 4, left: -24, bottom: 0 }}>
              <XAxis
                dataKey="hour"
                tick={{ fontSize: 10, fill: "#5E5B55", fontFamily: "JetBrains Mono" }}
                interval={2}
                axisLine={{ stroke: "#DDD7CA" }}
                tickLine={false}
              />
              <YAxis
                allowDecimals={false}
                tick={{ fontSize: 10, fill: "#5E5B55", fontFamily: "JetBrains Mono" }}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip
                cursor={{ fill: "#EFECE4" }}
                contentStyle={{
                  backgroundColor: "#FFFFFF",
                  border: "1px solid #DDD7CA",
                  borderRadius: "4px",
                  fontSize: "11px",
                  fontFamily: "JetBrains Mono",
                }}
              />
              <Bar dataKey="commits" fill="#161513" radius={[2, 2, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}
