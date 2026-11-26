const STOP = new Set(["的", "了", "在", "和", "与"]);

function tokens(names: string[]) {
  return [...new Set(names.map((item) => item.trim()).filter((item) => item.length >= 2 && !STOP.has(item)))].sort(
    (a, b) => b.length - a.length,
  );
}

export function HighlightAnswer({
  text,
  brands,
}: {
  text: string;
  brands: { name: string; role?: string }[];
}) {
  const names = tokens(brands.map((item) => item.name));
  if (!text) return null;
  if (!names.length) {
    return <p className="whitespace-pre-wrap text-sm leading-7">{text}</p>;
  }
  const pattern = new RegExp(`(${names.map((item) => item.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "g");
  const parts = text.split(pattern);
  const roleOf = new Map(brands.map((item) => [item.name, item.role]));
  return (
    <p className="whitespace-pre-wrap text-sm leading-7">
      {parts.map((part, index) => {
        const role = roleOf.get(part);
        if (!role) return <span key={index}>{part}</span>;
        const tone = role === "self" ? "bg-gold/30 text-ink" : "bg-white/10 text-[#e8d9b8]";
        return (
          <mark key={index} className={`rounded-sm px-0.5 ${tone}`}>
            {part}
          </mark>
        );
      })}
    </p>
  );
}
