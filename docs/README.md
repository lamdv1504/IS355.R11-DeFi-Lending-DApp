# Tài liệu thiết kế

Tài liệu được sắp xếp theo thành viên phụ trách. Giữ tài liệu và tệp đính kèm trong thư mục của người phụ trách.

| Thành viên | Thư mục | Nội dung |
|---|---|---|
| Hiếu | [Hieu](Hieu/README.md) | Đặc tả Smart Contract và mô hình kinh tế |
| Hùng | [Hung](Hung/README.md) | Token, NFT và hướng dẫn bàn giao |
| Lâm | [Lam](Lam/README.md) | Wireframe, luồng giao diện và hợp đồng API |
| Quân | [Quan](Quan/README.md) | Môi trường, blockchain, Web3.py và MetaMask |

## Bảng ánh xạ đường dẫn theo Kế hoạch gốc (`Kế_hoạch_Blockchain.xlsx`)

Để tránh trùng lặp và giữ ranh giới sở hữu theo từng thành viên, một số đường dẫn dự kiến ở bảng kế hoạch ban đầu được chuẩn hóa vị trí thực tế như sau (2 file chỉ mục nhẹ [`docs/smart_contract_spec.md`](smart_contract_spec.md) và [`docs/ui_wireframes.md`](ui_wireframes.md) được bổ sung để đường dẫn theo kế hoạch gốc luôn mở thẳng tới bản chính thức):

| ID | Đường dẫn / Tên dự kiến trong Kế hoạch | Vị trí chính thức trong Repository | Ghi chú chuẩn hóa |
|---|---|---|---|
| `HI01` | `docs/smart_contract_spec.md` | [`docs/Hieu/smart_contract_spec.md`](Hieu/smart_contract_spec.md) | Có file chỉ mục tại [`docs/smart_contract_spec.md`](smart_contract_spec.md) dẫn thẳng tới bản chính thức của Hiếu. |
| `L01` | `docs/ui_wireframes.md` | [`docs/Lam/ui_wireframes.md`](Lam/ui_wireframes.md) | Có file chỉ mục tại [`docs/ui_wireframes.md`](ui_wireframes.md), kèm 4 sơ đồ SVG & Draw.io trong [`docs/Lam/wireframes/`](Lam/wireframes/). |
| `L02` | `frontend/src/pages/LendingDashboard.jsx` | [`frontend/src/app/page.tsx`](../frontend/src/app/page.tsx), [`frontend/src/components/live-lending-dashboard.tsx`](../frontend/src/components/live-lending-dashboard.tsx), [`frontend/src/components/sample-lending-dashboard.tsx`](../frontend/src/components/sample-lending-dashboard.tsx) | Chuẩn hóa từ Pages Router JSX sang Next.js 16 App Router TypeScript. |
| `L03` | `frontend/src/pages/BorrowingConsole.jsx`, `components/HealthFactorGauge.jsx` | [`frontend/src/app/borrow/page.tsx`](../frontend/src/app/borrow/page.tsx), [`frontend/src/components/live-borrowing-console.tsx`](../frontend/src/components/live-borrowing-console.tsx), [`frontend/src/components/sample-borrowing-console.tsx`](../frontend/src/components/sample-borrowing-console.tsx), [`frontend/src/components/health-factor-gauge.tsx`](../frontend/src/components/health-factor-gauge.tsx) | Đồng hồ Health Factor 3 cấp độ tách riêng component TypeScript và dùng chung cho Borrowing Console (`Live` & `Sample`). |
| `L04` | `frontend/src/pages/IpfsHub.jsx`, `components/InterestChart.jsx` | [`frontend/src/app/documents/page.tsx`](../frontend/src/app/documents/page.tsx), [`frontend/src/app/analytics/page.tsx`](../frontend/src/app/analytics/page.tsx), [`frontend/src/components/document-hub.tsx`](../frontend/src/components/document-hub.tsx), [`frontend/src/components/analytics-dashboard.tsx`](../frontend/src/components/analytics-dashboard.tsx), [`frontend/src/components/interest-chart.tsx`](../frontend/src/components/interest-chart.tsx), [`frontend/src/components/analytics-charts.tsx`](../frontend/src/components/analytics-charts.tsx) | Tách riêng `/documents/` và `/analytics/`, tải động biểu đồ Recharts để tối ưu JS bundle. |
| `L05` | `frontend/src/services/api.js` | [`frontend/src/lib/wallet-client.ts`](../frontend/src/lib/wallet-client.ts), [`frontend/src/lib/ipfs-hub.ts`](../frontend/src/lib/ipfs-hub.ts), [`frontend/src/components/wallet-provider.tsx`](../frontend/src/components/wallet-provider.tsx) | Kiến trúc TypeScript chia tầng cho EIP-1193 MetaMask, phiên ký EIP-191 và API Q05. |
| `Q05` | Endpoint nháp (`/api/pool-overview`, `/api/tx/prepare-*`, `/api/demo/fast-forward-time`) | Hợp đồng REST chính thức [`docs/Lam/l01_api_contract.md`](Lam/l01_api_contract.md) (`/api/pool`, `/api/transactions/prepare`, `/api/demo/time`, `/api/ipfs/*`, `/api/analytics/rates`) | Thống nhất giữa Backend `Q05` ([`backend/api/`](../backend/api/)) và Frontend `L05`. |
