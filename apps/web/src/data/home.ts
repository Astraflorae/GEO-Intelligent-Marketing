export type ScopeId = "all" | "nanshan" | "jiang" | "chengming";
export type RangeId = "7d" | "30d" | "quarter";

export const scopes: { id: ScopeId; label: string }[] = [
  { id: "all", label: "全部商家" },
  { id: "nanshan", label: "南山茶事" },
  { id: "jiang", label: "江岸烘焙" },
  { id: "chengming", label: "澄明口腔" },
];

export const ranges: { id: RangeId; label: string }[] = [
  { id: "7d", label: "7 天" },
  { id: "30d", label: "30 天" },
  { id: "quarter", label: "本季" },
];

export type HomeModel = {
  visibility: number;
  mention: number;
  citation: number;
  delta: number;
  score: number;
  dates: string[];
  mentionSeries: number[];
  citationSeries: number[];
  rivals: { name: string; value: number; self?: boolean }[];
  models: { name: string; citation: number }[];
  tasks: { id: string; name: string; merchant: string; progress: number; state: string }[];
  findings: { name: string; score: number }[];
  suggestions: { id: string; title: string; merchant: string; detail: string }[];
};

const dates = ["10-20", "10-27", "11-03", "11-10", "11-17", "11-24"];

function wave(base: number, lift: number) {
  return [0, 0.6, -0.4, 1.1, 1.6, 2.2].map((step) => Math.round((base + step * lift) * 10) / 10);
}

export function buildHome(scope: ScopeId, range: RangeId): HomeModel {
  const lift = range === "7d" ? 0.7 : range === "quarter" ? 1.25 : 1;
  const table = {
    all: { visibility: 42.6, mention: 31.4, citation: 18.2, delta: 3.1, score: 76 },
    nanshan: { visibility: 48.2, mention: 36, citation: 22.4, delta: 2.4, score: 84 },
    jiang: { visibility: 33.1, mention: 22.4, citation: 11, delta: -0.6, score: 64 },
    chengming: { visibility: 29.4, mention: 34.1, citation: 9.2, delta: -1.8, score: 58 },
  }[scope];
  const focus = scope === "all" ? "组合" : scopes.find((item) => item.id === scope)?.label ?? "";
  return {
    ...table,
    visibility: Math.round(table.visibility * (range === "quarter" ? 1.04 : 1) * 10) / 10,
    dates: range === "7d" ? dates.slice(3) : dates,
    mentionSeries: wave(table.mention - 4, lift).slice(range === "7d" ? 3 : 0),
    citationSeries: wave(table.citation - 3, lift * 0.8).slice(range === "7d" ? 3 : 0),
    rivals: [
      { name: focus === "组合" ? "在管商家" : focus, value: table.mention, self: true },
      { name: "品类领先者", value: Math.round(table.mention * 1.28) },
      { name: "邻近竞品", value: Math.round(table.mention * 0.72) },
    ],
    models: [
      { name: "示意模型 A", citation: Math.round(table.citation * 1.15) },
      { name: "示意模型 B", citation: table.citation },
      { name: "示意模型 C", citation: Math.round(table.citation * 0.62) },
    ],
    tasks: [
      { id: "t1", name: "周末场景提问", merchant: scope === "jiang" ? "江岸烘焙" : "南山茶事", progress: 100, state: "已回传" },
      { id: "t2", name: "儿童齿科对比", merchant: "澄明口腔", progress: scope === "chengming" ? 68 : 40, state: "扫描中" },
      { id: "t3", name: "到店决策问题", merchant: "拾光花店", progress: 12, state: "排队" },
    ].filter((task) => scope === "all" || task.merchant.includes(focus.slice(0, 2))),
    findings: [
      { name: "可访问性", score: Math.min(96, table.score + 8) },
      { name: "结构化数据", score: Math.max(36, table.score - 22) },
      { name: "可引用性", score: table.score - 6 },
      { name: "实体一致", score: table.score + 2 },
    ],
    suggestions: [
      { id: "s1", title: "把价格写成可引用的正文", merchant: "江岸烘焙", detail: "示意诊断发现价格只在图片里。建议改成带单位和限定条件的一段文字。" },
      { id: "s2", title: "补齐机构结构化数据", merchant: "澄明口腔", detail: "示意页面缺少机构类型的结构化信息，店名、地址和主营不易被同时识别。" },
      { id: "s3", title: "核对门店地址冲突", merchant: "拾光花店", detail: "官网与公开目录的门牌不一致。示意规则不会自动合并。" },
      { id: "s4", title: "茶单写明产地与年份", merchant: "南山茶事", detail: "示意页面只写了茶名。补上产地和年份后，回答更容易引用具体事实。" },
    ].filter((item) => scope === "all" || item.merchant.includes(focus.slice(0, 2))),
  };
}
