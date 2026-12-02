import {
  Bar,
  BarChart,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ContributorStat } from "../types/api";

interface ContributorChartProps {
  contributors: ContributorStat[];
}

export function ContributorChart({ contributors }: ContributorChartProps) {
  const top = contributors.slice(0, 8).map((c) => ({
    name: c.author_name.length > 14 ? `${c.author_name.slice(0, 13)}…` : c.author_name,
    daytime: Math.max(0, c.commits - c.late_night_commits),
    lateNight: c.late_night_commits,
  }));

  return (
    <div className="rounded border border-hairline bg-surface p-5">
      <div>
        <h2 className="font-serif text-lg font-semibold text-ink">
          Contributor Volume &amp; Late-Night Share
        </h2>
        <p className="font-mono text-[11px] text-ink-muted">
          Top contributors split by daytime vs. 22:00–04:59 commits
        </p>
      </div>

      {top.length === 0 ? (
        <p className="py-12 text-center font-mono text-xs text-ink-muted">
          No contributor data available.
        </p>
      ) : (
        <div className="mt-4 h-72 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={top}
              layout="vertical"
              margin={{ top: 4, right: 16, left: 10, bottom: 4 }}
            >
              <XAxis
                type="number"
                allowDecimals={false}
                tick={{ fontSize: 10, fill: "#5E5B55", fontFamily: "JetBrains Mono" }}
                axisLine={{ stroke: "#DDD7CA" }}
                tickLine={false}
              />
              <YAxis
                type="category"
                dataKey="name"
                width={96}
                tick={{ fontSize: 11, fill: "#161513", fontFamily: "JetBrains Mono" }}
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
              <Legend
                wrapperStyle={{ fontSize: "11px", fontFamily: "JetBrains Mono" }}
              />
              <Bar
                dataKey="daytime"
                name="Regular hours"
                stackId="a"
                fill="#1E5B4C"
                radius={[0, 0, 0, 0]}
              />
              <Bar
                dataKey="lateNight"
                name="Late night"
                stackId="a"
                fill="#C8432B"
                radius={[0, 2, 2, 0]}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
