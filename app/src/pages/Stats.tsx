// F-12：阅读统计面板（时长/页数/每日趋势/本本统计）。
// 与 Tk 侧共用 reading-stats.json；有效阅读判定 ≥30s 才算一次会话。
import { useEffect, useState } from "react";
import { api, type StatsOverview } from "../lib/core";
import { Panel, Stat } from "../components/ui";

export function formatDuration(sec: number): string {
  const s = Math.max(0, Math.round(Number(sec) || 0));
  if (s < 60) return `${s} 秒`;
  const m = Math.floor(s / 60);
  const h = Math.floor(m / 60);
  const rem = s % 60;
  if (h > 0) return `${h} 小时 ${m % 60} 分`;
  return rem ? `${m} 分 ${rem} 秒` : `${m} 分钟`;
}

function shortDay(day: string): string {
  return day.slice(5);
}

export default function Stats() {
  const [data, setData] = useState<StatsOverview | null>(null);
  const [error, setError] = useState("");
  const load = () =>
    api.statsOverview(14).then(setData).catch((e) => setError(String(e)));
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const maxSec = Math.max(1, ...(data?.daily || []).map((d) => d.seconds));
  const activeDays = (data?.daily || []).filter((d) => d.seconds >= 1).length;

  return (
    <Panel
      title="阅读统计"
      eyebrow="READING STATS"
      loading={!data && !error}
      error={error}
      onRetry={load}
    >
      {data && (
        <>
          <div className="stat-grid">
            <Stat label="累计时长" value={formatDuration(data.total.seconds)} />
            <Stat label="翻页数" value={data.total.pages} unit="页" />
            <Stat label="有效会话" value={data.total.sessions} unit="次" />
            <Stat label="活跃天数" value={activeDays} unit="天" />
          </div>

          <section className="stats-section">
            <h2>每日趋势（近 14 天）</h2>
            <div className="stats-trend">
              {data.daily.map((d) => (
                <div className="trend-col" key={d.day} title={`${d.day} · ${formatDuration(d.seconds)} · ${d.pages} 页`}>
                  <div className="trend-bar-wrap">
                    <div
                      className="trend-bar"
                      style={{ height: `${d.seconds > 0 ? Math.max(4, (d.seconds / maxSec) * 100) : 0}%` }}
                    />
                  </div>
                  <span className="trend-day">{shortDay(d.day)}</span>
                </div>
              ))}
            </div>
            <p className="panel-note">有效阅读：单次连续阅读 ≥30 秒才计一次会话，与桌面版一致。</p>
          </section>

          <section className="stats-section">
            <h2>按本统计</h2>
            {data.books.length === 0 ? (
              <p className="empty-state">还没有阅读记录，打开一本书开始阅读吧。</p>
            ) : (
              <table className="stats-table">
                <thead>
                  <tr>
                    <th>书名</th>
                    <th>时长</th>
                    <th>页数</th>
                    <th>会话</th>
                    <th>最近阅读</th>
                  </tr>
                </thead>
                <tbody>
                  {data.books.map((b) => (
                    <tr key={b.key}>
                      <td>{b.title || b.key}</td>
                      <td>{formatDuration(b.seconds)}</td>
                      <td>{b.pages}</td>
                      <td>{b.sessions}</td>
                      <td>
                        {b.at
                          ? new Date(b.at * 1000).toLocaleDateString("zh-CN")
                          : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        </>
      )}
    </Panel>
  );
}
