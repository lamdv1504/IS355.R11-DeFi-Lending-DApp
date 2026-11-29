# Báo cáo và minh chứng kiểm thử của Quân (Q01–Q07)

Tổng hợp kết quả kiểm thử tự động (`pytest`), kiểm thử live trên Hardhat Local (`31337`) + **IPFS Kubo v0.43.2 live daemon**, và kiểm chứng trực tiếp trên Ethereum Sepolia Testnet (`11155111`).

| Task | Phạm vi | Báo cáo chi tiết | Trạng thái |
|---|---|---|---|
| **Q01** | Môi trường Hardhat 31337, Sepolia RPC 11155111, `.env.example`, guard private key | [q01_environment_validation.md](./q01_environment_validation.md) | **PASS** (Unit + Live RPC) |
| **Q02** | `Web3Service`, `PriceOracle`, `get_liquidation_preview()`, ước lượng Gas, ABI NFT | [q02_web3_service_validation.md](./q02_web3_service_validation.md) | **PASS** (Unit + Live Local/Sepolia) |
| **Q03 & Q04** | Loan Agreement PDF, Credit Report JSON, Audit Logs JSON/CSV, AES-256-GCM, RBAC, **Live Pin IPFS Kubo** | [q03_q04_ipfs_e2e_validation.md](./q03_q04_ipfs_e2e_validation.md) | **PASS** (Live Pin Kubo thật + ảnh Gateway + RBAC) |
| **Q05** | FastAPI REST API, EIP-191 Auth, RBAC, `TRANSFER_LENDING_POSITION_NFT`, `series`, `allowance`/`preview`, tương thích L04 | [q05_api_rbac_validation.md](./q05_api_rbac_validation.md) | **PASS** (Unit + Live Hardhat/Sepolia + 20 kịch bản L04 TS) |
| **Q06** | One-Click `start_all.bat`/`.sh`, `deploy_and_seed.py` (`4.54s <= 30s`), dual-network frontend config, **Live Pin Kubo**, Sepolia 7/7 contracts | [q06_deploy_and_sepolia_validation.md](./q06_deploy_and_sepolia_validation.md) | **PASS** (Unit + Live Local + Kubo + Live Sepolia 7/7) |
| **Q07** | Chặn lỗi 75% LTV / thanh khoản / số dư / `HF >= 1.0` / Reject & OOG, RBAC & AES-256-GCM, Sepolia guards, **IPFS Kubo `--offline` fallback**, **diễn tập 3 vòng (`78/78 tx`, `0` lỗi)**, **Chrome UI + MetaMask Gas & Reject** | [security_and_demo_checklist.md](../security_and_demo_checklist.md) ([JSON raw](./q07_verification_results.json)) | **PASS hoàn chỉnh (Tự động + Live Full-Stack + Chrome/MetaMask thật)** |

## Ảnh minh chứng trong `reports/Quan/screenshots/`

### IPFS Kubo Live Gateway (Tiêu chí 3)
- [ipfs_01_audit_logs_gateway.png](./screenshots/ipfs_01_audit_logs_gateway.png) — Mở trực tiếp CID **Audit Logs JSON (PUBLIC)** trên Kubo Gateway thật (`HTTP 200`, `contains_pii: false`, có đủ kỳ `SIMULATED` và `ON_CHAIN`).
- [ipfs_02_private_ciphertext_gateway.png](./screenshots/ipfs_02_private_ciphertext_gateway.png) — Mở trực tiếp CID **Loan Agreement PDF (PRIVATE)** trên Kubo Gateway thật (`HTTP 200`, chỉ hiển thị phong bì mã hóa `AES-256-GCM`, không rò rỉ `%PDF-` bản rõ).

### Ethereum Sepolia Etherscan (Tiêu chí 1 & 4)
- [sepolia_01_lending_pool_contract.png](./screenshots/sepolia_01_lending_pool_contract.png) — Hợp đồng lõi `LendingPool` trên Sepolia (`0x2BC016744561Dca45a1398dF4309572ccB66a0c1`).
- [sepolia_02_price_oracle_contract.png](./screenshots/sepolia_02_price_oracle_contract.png) — Hợp đồng `PriceOracle` trên Sepolia (`0x85cdeb0BA90C69006D61f13F131BC03f16Da484a`).
- [sepolia_03_deployer_all_7_contracts.png](./screenshots/sepolia_03_deployer_all_7_contracts.png) — Ví Deployer Sepolia (`0x3bEda0f07bf14749B907707b6D48135f2B1a73E7`) thể hiện đủ 7 giao dịch deploy hợp đồng, bind và smoke-test.
- [sepolia_04_tx_deposit_lender.png](./screenshots/sepolia_04_tx_deposit_lender.png) — Giao dịch `depositLender` (`Success`, nạp `500 MyUSDT`, mint `LendingPositionNFT #1`).
- [sepolia_05_tx_deposit_collateral_nft.png](./screenshots/sepolia_05_tx_deposit_collateral_nft.png) — Giao dịch `depositCollateral` (`Success`, khóa `CollateralNFT #1`, mint `CollateralReceiptNFT #1`).
- [sepolia_06_tx_borrow.png](./screenshots/sepolia_06_tx_borrow.png) — Giao dịch `borrow` (`Success`, vay `100 MyUSDT`, mint `100 DEBT`).
- [sepolia_07_tx_repay.png](./screenshots/sepolia_07_tx_repay.png) — Giao dịch `repay` (`Success`, trả gốc + lãi `100.000005... MyUSDT`, burn `DEBT` & `CollateralReceiptNFT #1`, hoàn trả `CollateralNFT #1`).

### Q07 Live Chrome UI, MetaMask EIP-191 & IPFS CID Hub
- [q07_ui_01_metamask_eip191_sign.jpg](./screenshots/q07_ui_01_metamask_eip191_sign.jpg) — Kết nối ví MetaMask thật trên Chrome (`127.0.0.1:3000`) & popup `"Yêu cầu chữ ký"` EIP-191 (`personal_sign`).
- [q07_ui_02_lending_dashboard_local.png](./screenshots/q07_ui_02_lending_dashboard_local.png) — Trang Lending Dashboard `/` trên mạng Hardhat Local `31337` (`Block #24`, `1.000 MyUSDT`).
- [q07_ui_03_borrowing_console_local.png](./screenshots/q07_ui_03_borrowing_console_local.png) — Trang Borrowing Console `/borrow/` trên Hardhat Local `31337` (`Thanh khoản Pool: 1.000 MyUSDT`).
- [q07_ui_04_ipfs_hub_retrieve_cid.png](./screenshots/q07_ui_04_ipfs_hub_retrieve_cid.png) — Trang Hồ sơ IPFS `/documents/` truy xuất live CID `bafkreifeizqar72mvdjqijyk4dycihkbjfx4btgaexn33qijw3mstt2jcu`, huy hiệu `SHA-256 bản gốc do backend xác minh` và bảng Audit Logs.
- [q07_ui_05_analytics_12m_local.png](./screenshots/q07_ui_05_analytics_12m_local.png) — Trang Phân tích `/analytics/` biểu đồ Recharts 12 tháng trực tiếp từ `GET /api/analytics/rates` (`Local 31337`).
- [q07_ui_06_analytics_sepolia_ipfs_cid.png](./screenshots/q07_ui_06_analytics_sepolia_ipfs_cid.png) — Trang Phân tích `/analytics/` trên Sepolia render biểu đồ từ nguồn `IPFS CID` khi RPC công khai giới hạn dải block `eth_getLogs`.
- [q07_ui_07_web_pending_approval_quote.png](./screenshots/q07_ui_07_web_pending_approval_quote.png) — Hộp thoại Web `Gửi MyUSDT` (`Lender A`, `1000,0 MyUSDT`, trạng thái `PENDING_APPROVAL` chờ cấp quyền trước khi ước lượng gas thao tác chính).
- [q07_ui_08_metamask_approve_gas_popup.png](./screenshots/q07_ui_08_metamask_approve_gas_popup.png) — Popup MetaMask thật (`Lender A`, `Hardhat Local`, `Giới hạn chi tiêu 1.000`) hiển thị **`Phí mạng: 0,10 US$ / ETH`** và nút `Hủy` / `Xác nhận`.
- [q07_ui_09_metamask_reject_ui_toast.png](./screenshots/q07_ui_09_metamask_reject_ui_toast.png) — Giao diện Web sau khi bấm **`Hủy` (`Reject`)** trên MetaMask: hiển thị toast lỗi `"Bạn đã từ chối yêu cầu trong MetaMask."`, giữ nguyên trạng thái ví/Pool (`Block #24`).
