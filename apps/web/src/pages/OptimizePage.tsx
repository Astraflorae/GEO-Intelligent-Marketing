import { useState } from "react";
import { listMerchants } from "../api/merchants";
import { MerchantAnalysis } from "../degeo/MerchantAnalysis";
import { Research } from "../degeo/Research";
import { TaskBoard } from "../degeo/TaskBoard";
import { Alert } from "../degeo/ui";
import { useResource } from "../degeo/useResource";
import { PageFrame } from "../visual/PageFrame";
import "../degeo/optimize.css";

const pages = {
  merchant: {
    kicker: "智能诊断 · GEO",
    title: "智能优化分析",
    lede: "对照已存的 AI 回答、官网和知识库，找出品牌在哪些需求上缺少证据。分析不会发起联网监测或修改官网。",
  },
  tasks: {
    kicker: "官网优化 · 实施清单",
    title: "优化任务",
    lede: "按优先级处理各次分析汇总的任务。先核实依据，再按验收条件人工检查。这里不会自动修改官网。",
  },
  research: {
    kicker: "科研中心 · DE-GEO",
    title: "算法研究",
    lede: "运行单问分析，核对双层证据、意图标签、工具轨迹和优先级计算。仅读取已存数据，不训练模型。",
  },
};

type OptimizePageProps = {
  view?: keyof typeof pages;
  merchantId?: string;
  onMerchantChange?: (id: string) => void;
};

const directory = () => listMerchants({});

export function OptimizePage(props: OptimizePageProps = {}) {
  const { view = "merchant", merchantId, onMerchantChange } = props;
  const merchants = useResource(directory);
  const [localId, setLocalId] = useState<string>();
  const controlled = Object.hasOwn(props, "merchantId") || onMerchantChange !== undefined;
  const id = controlled ? merchantId || "" : localId ?? merchants.data?.[0]?.id ?? "";
  const selected = merchants.data?.find(row => row.id === id);
  const key = `${view}:${id}`;

  return (
    <div className="dg">
      <PageFrame {...pages[view]} actions={
        <label className="dg-field">
          当前商家
          <select value={selected?.id || ""} disabled={!merchants.data?.length || (controlled && !onMerchantChange)}
            onChange={event => controlled ? onMerchantChange?.(event.target.value) : setLocalId(event.target.value)}>
            <option value="">请选择商家</option>
            {merchants.data?.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}
          </select>
        </label>
      }>
        {merchants.error ? <Alert retry={merchants.retry}>无法读取商家目录。{merchants.error}</Alert>
          : merchants.loading ? <p role="status">正在载入商家…</p>
          : !selected ? <p className="dg-panel" role="status">{merchants.data?.length ? "请选择商家后继续。" : "尚未配置商家，请先在商家管理中添加商家。"}</p>
          : view === "merchant" ? <MerchantAnalysis key={key} merchant={selected} />
          : view === "tasks" ? <TaskBoard key={key} merchant={selected} />
          : <Research key={key} merchant={selected} />}
      </PageFrame>
    </div>
  );
}
