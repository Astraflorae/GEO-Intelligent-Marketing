import { useEffect, useState } from "react";
import { Link } from "react-router";
import { listPlatforms, testConnection, type MonitoringPlatform } from "../api/monitoring";

export function MonitorDebugPage() {
  const [platforms, setPlatforms] = useState<MonitoringPlatform[]>([]);
  const [probe, setProbe] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    listPlatforms(true)
      .then(setPlatforms)
      .catch(() => setError("平台名单读取失败。"));
  }, []);

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-pine">DEBUG</p>
          <h1 className="mt-2 text-4xl font-semibold text-ink">技术调试</h1>
          <p className="mt-2 max-w-xl text-sm text-muted">给实施人员看接入状态。普通监测流程不需要打开这里。默认连接检查不会产生费用。</p>
        </div>
        <Link to="/monitors" className="text-sm text-pine">
          返回监测
        </Link>
      </div>
      {error ? <p className="mt-4 text-sm text-[#9a5a4a]">{error}</p> : null}
      <section className="mt-8 rounded-[28px] bg-jade p-6">
        <ul className="space-y-4 text-sm">
          {platforms.map((item) => (
            <li key={item.id} className="border-t border-line pt-3 first:border-t-0 first:pt-0">
              <p className="font-medium">{item.name}</p>
              <p className="mt-1 text-xs text-muted">
                {item.kind_label} · {item.availability_label} · {item.queue_role_label}
              </p>
              <p className="mt-1 text-xs text-muted">{item.note}</p>
              {item.env_keys?.length ? <p className="mt-1 font-mono text-[11px] text-pine">{item.env_keys.join(" · ")}</p> : null}
            </li>
          ))}
        </ul>
        <button
          type="button"
          disabled={busy}
          className="mt-6 rounded-full border border-ink px-4 py-2 text-sm"
          onClick={() => {
            setBusy(true);
            Promise.all([
              testConnection({ platform: "qwen-web-search", live: false, debug: true }),
              testConnection({ platform: "doubao-web-search", live: false, debug: true }),
            ])
              .then(([qwen, doubao]) =>
                setProbe(
                  `${qwen.note}${qwen.configured ? " 通义已配置。" : " 通义未配置。"}${doubao.configured ? " 方舟已配置。" : " 方舟未配置。"}`,
                ),
              )
              .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "连接检查失败。"))
              .finally(() => setBusy(false));
          }}
        >
          通义 / 方舟连接检查（不调用）
        </button>
        {probe ? <p className="mt-3 text-xs text-pine">{probe}</p> : null}
      </section>
    </div>
  );
}
