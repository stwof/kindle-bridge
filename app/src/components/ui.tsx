// 跨页面共享的小组件：面板骨架、统计卡、错误框、加载态。
import type { ReactNode } from "react";

export function Panel({
  title,
  eyebrow,
  children,
  error,
  loading,
  onRetry,
}: {
  title: string;
  eyebrow: string;
  children?: ReactNode;
  error?: string;
  loading?: boolean;
  onRetry?: () => void;
}) {
  return (
    <div className="panel">
      <header className="panel-head">
        <p className="eyebrow">{eyebrow}</p>
        <h1>{title}</h1>
      </header>
      {loading ? (
        <Loading />
      ) : error ? (
        <ErrorBox error={error} onRetry={onRetry} />
      ) : (
        children
      )}
    </div>
  );
}

export function Loading({ text = "加载中…" }: { text?: string }) {
  return <p className="muted">{text}</p>;
}

export function ErrorBox({
  error,
  title = "出错了",
  onRetry,
}: {
  error: string;
  title?: string;
  onRetry?: () => void;
}) {
  return (
    <div className="error-box">
      <b>{title}</b>
      <pre>{error}</pre>
      {onRetry && (
        <button className="ghost" onClick={onRetry}>
          重试
        </button>
      )}
    </div>
  );
}

export function Stat({
  label,
  value,
  unit,
}: {
  label: string;
  value: string | number;
  unit?: string;
}) {
  return (
    <div className="stat">
      <span className="stat-label">{label}</span>
      <strong>
        {value}
        {unit && <span className="stat-unit">{unit}</span>}
      </strong>
    </div>
  );
}
