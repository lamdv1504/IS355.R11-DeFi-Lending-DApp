# Tài liệu thiết kế

Tài liệu được sắp xếp theo thành viên phụ trách. Giữ tài liệu và tệp đính kèm trong thư mục của người phụ trách.

| Thành viên | Thư mục | Nội dung |
|---|---|---|
| Hiếu | [Hieu](Hieu/README.md) | Đặc tả Smart Contract và mô hình kinh tế |
| Hùng | [Hung](Hung/README.md) | Token, NFT và hướng dẫn bàn giao |
| Lâm | [Lam](Lam/README.md) | Wireframe, luồng giao diện và hợp đồng API |
| Quân | [Quan](Quan/README.md) | Môi trường, blockchain, Web3.py và MetaMask |

## Bảng ánh xạ đường dẫn theo Kế hoạch gốc (`Kế_hoạch_Blockchain.xlsx`)

Để tránh trùng lặp và giữ ranh giới sở hữu theo từng thành viên, một số đường dẫn dự kiến ở bảng kế hoạch ban đầu được chuẩn hóa vị trí thực tế như sau:

| Đường dẫn / Tên dự kiến trong Kế hoạch | Vị trí chính thức trong Repository | Ghi chú chuẩn hóa |
|---|---|---|
| `docs/smart_contract_spec.md` (`HI01`) | [`docs/Hieu/smart_contract_spec.md`](Hieu/smart_contract_spec.md) | Đặt trong thư mục của Hiếu để đồng nhất cấu trúc `docs/<ThanhVien>/`. |
| `docs/ui_wireframes.md` (`L01`) | [`docs/Lam/ui_wireframes.md`](Lam/ui_wireframes.md) | Kèm 4 sơ đồ SVG & Draw.io trong [`docs/Lam/wireframes/`](Lam/wireframes/). |
| `frontend/src/pages/LendingDashboard.jsx`, `BorrowingConsole.jsx`, `IpfsHub.jsx`, `frontend/src/services/api.js` (`L02–L05`) | [`frontend/src/app/`](../frontend/src/app/) (`/`, `/borrow`, `/documents`, `/analytics`) và [`frontend/src/lib/wallet-client.ts`](../frontend/src/lib/wallet-client.ts) | Chuẩn hóa từ Pages Router JSX sang Next.js 16 App Router TypeScript. |
| Endpoint nháp `Q05` (`/api/pool-overview`, `/api/tx/prepare-*`, `/api/demo/fast-forward-time`) | Hợp đồng REST chính thức [`docs/Lam/l01_api_contract.md`](Lam/l01_api_contract.md) (`/api/pool`, `/api/transactions/prepare`, `/api/demo/time`, `/api/ipfs/*`, `/api/analytics/rates`) | Thống nhất giữa Backend `Q05` ([`backend/api/`](../backend/api/)) và Frontend `L05`. |
