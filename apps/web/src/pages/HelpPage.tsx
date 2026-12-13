import { useState } from "react";
import { HELP_TOPICS } from "../help/topics";
import { PageFrame } from "../visual/PageFrame";

export function HelpPage() {
  const [open, setOpen] = useState(HELP_TOPICS[0]?.id || "");
  return (
    <PageFrame
      kicker="HELP"
      title="使用帮助"
      lede="普通用户按业务顺序使用：选商家 → 诊断官网 → 采集知识 → 监测 → 分析 → 处理任务。科研细节在科研中心。监测增强与历史题关联因额度暂停，未在本轮交付。"
    >
      <ul className="mt-6 space-y-3">
        {HELP_TOPICS.map((topic) => {
          const expanded = open === topic.id;
          return (
            <li key={topic.id} className="jade-glass-report p-4">
              <button type="button" className="w-full text-left text-sm text-ink" onClick={() => setOpen(expanded ? "" : topic.id)}>
                {topic.title}
              </button>
              {expanded
                ? topic.body.map((line) => (
                    <p key={line} className="mt-2 text-sm leading-7 text-muted">
                      {line}
                    </p>
                  ))
                : null}
            </li>
          );
        })}
      </ul>
    </PageFrame>
  );
}
