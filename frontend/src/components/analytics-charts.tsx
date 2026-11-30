"use client";

import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { AuditEntry, ratesChartData, walletChartData } from "@/lib/ipfs-hub";
import { amountLabel } from "@/lib/wad";

const COLORS = ["#245bd6", "#8baddf", "#bd541d", "#52627b"];
const tooltipStyle = {
  borderRadius: 8,
  border: "1px solid var(--line)",
  color: "var(--ink)",
  background: "white",
  boxShadow: "none",
  fontSize: 14,
};

type RatesRows = ReturnType<typeof ratesChartData>;
type WalletRows = ReturnType<typeof walletChartData>;

export function RatesAnalyticsChart({
  chartRows,
  displayed,
}: {
  chartRows: RatesRows;
  displayed: AuditEntry[];
}) {
  return (
    <div
      className="analytics-chart"
      role="img"
      aria-label={
        "Biểu đồ cột APY gửi và vay của " +
        chartRows.length +
        " tháng. Cột nhạt là dữ liệu mô phỏng; cột đậm là dữ liệu on-chain. Bảng số liệu chi tiết ở bên dưới."
      }
    >
      <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 800, height: 320 }}>
        <BarChart data={chartRows} margin={{ left: -18, right: 20, top: 18, bottom: 0 }} accessibilityLayer>
          <CartesianGrid vertical={false} stroke="var(--line)" strokeDasharray="3 5" />
          <XAxis dataKey="period" tick={{ fill: "var(--muted)", fontSize: 12 }} tickLine={false} axisLine={false} minTickGap={24} />
          <YAxis tickFormatter={(v) => v + "%"} tick={{ fill: "var(--muted)", fontSize: 12 }} tickLine={false} axisLine={false} width={62} />
          <Tooltip
            contentStyle={tooltipStyle}
            formatter={(v, name) => [Number(v).toLocaleString("vi-VN", { maximumFractionDigits: 4 }) + "%", name]}
            labelFormatter={(label) => {
              const row = displayed.find((r) => r.period === label);
              return String(label) + " · " + row?.data_kind;
            }}
          />
          <Bar dataKey="sampleSupply" stackId="supply" name="APY gửi · SIMULATED" fill="#bfd2fb" stroke="#245bd6" strokeDasharray="3 2" maxBarSize={32} isAnimationActive={false} />
          <Bar dataKey="sampleBorrow" stackId="borrow" name="APY vay · SIMULATED" fill="#f3c9ad" stroke="#a84616" strokeDasharray="3 2" maxBarSize={32} isAnimationActive={false} />
          <Bar dataKey="chainSupply" stackId="supply" name="APY gửi · ON_CHAIN" fill="#245bd6" maxBarSize={32} isAnimationActive={false} />
          <Bar dataKey="chainBorrow" stackId="borrow" name="APY vay · ON_CHAIN" fill="#a84616" maxBarSize={32} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function WalletBalanceChart({ walletRows }: { walletRows: WalletRows }) {
  return (
    <div
      className="analytics-chart"
      role="img"
      aria-label="Bốn thanh so sánh MyUSDT khả dụng, giá trị thế chấp, nợ gốc DebtToken và lãi vay tích lũy. Nợ là nghĩa vụ phải trả, không cộng vào tổng tài sản."
    >
      <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 800, height: 320 }}>
        <BarChart data={walletRows} layout="vertical" margin={{ left: 0, right: 20, top: 8, bottom: 8 }} accessibilityLayer>
          <CartesianGrid horizontal={false} stroke="var(--line)" strokeDasharray="3 5" />
          <XAxis
            type="number"
            tickCount={3}
            tick={{ fill: "var(--muted)", fontSize: 12 }}
            tickFormatter={(v) => Number(v).toLocaleString("vi-VN", { notation: "compact" })}
            tickLine={false}
            axisLine={false}
          />
          <YAxis
            type="category"
            dataKey="key"
            width={86}
            tickFormatter={(v) =>
              ({ myusdt: "MyUSDT", collateral: "Thế chấp", debt: "Nợ gốc", interest: "Lãi vay" } as Record<string, string>)[v as string] || v
            }
            tick={{ fill: "var(--muted)", fontSize: 12 }}
            tickLine={false}
            axisLine={false}
          />
          <Tooltip
            contentStyle={tooltipStyle}
            labelFormatter={(_v, payload) => payload?.[0]?.payload?.name || ""}
            formatter={(_v, _name, context) => [amountLabel(context.payload.wad, 6) + " MyUSDT", "Giá trị"]}
          />
          <Bar dataKey="amount" name="MyUSDT" maxBarSize={38} isAnimationActive={false}>
            {walletRows.map((r, i) => (
              <Cell key={r.key} fill={COLORS[i]} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
