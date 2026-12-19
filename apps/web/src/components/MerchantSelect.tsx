import { useMerchant } from "../store";

type MerchantSelectProps = {
  allowAll?: boolean;
  emptyLabel?: string;
  className?: string;
  onPicked?: () => void;
};

export function MerchantSelect({
  allowAll = true,
  emptyLabel,
  className = "border-b border-line bg-transparent py-2 text-sm text-ink",
  onPicked,
}: MerchantSelectProps) {
  const { merchants, merchantId, setMerchantId, loading } = useMerchant();
  const blank = emptyLabel || (allowAll ? "全部商家" : "请选择商家");
  return (
    <select
      value={merchantId}
      disabled={loading}
      aria-label="当前商家"
      onChange={(event) => {
        setMerchantId(event.target.value);
        onPicked?.();
      }}
      className={`min-w-0 max-w-full truncate ${className}`}
    >
      <option value="">{blank}</option>
      {merchants.map((item) => (
        <option key={item.id} value={item.id}>
          {item.name}
        </option>
      ))}
    </select>
  );
}
