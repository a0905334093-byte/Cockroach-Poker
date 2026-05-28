# 吹牛大王：昆蟲卡牌多人房間版

## 功能與安全邊界

- 每間房可容納 4 位玩家，房主在到齊後開始，遊戲共 5 回合。
- 建立或加入房間會取得不可猜測的玩家 `token`。前端將 `{ roomId, token, name }` 存於 `localStorage`，重新整理後用原 token 恢復座位。
- 瀏覽器每 1.5 秒 polling `/api/rooms/{roomId}/state`，各房狀態完全分離。
- 所有狀態與動作 API（加入房間除外）都要求 `Authorization: Bearer <token>`。
- 伺服器限制操作身分與階段：僅房主開始、僅當回合描述者抽牌及宣稱、僅當回合判斷者相信或質疑。
- 狀態回應只含呼叫玩家自己的 `hand`。其他玩家只取得手牌張數；未揭示的 `actualCard` 僅回傳給當回合描述者。完成判斷後，該回合真實卡才作為公開結果出現。

## 本機啟動

需要 Python 3.10 以上。

```powershell
cd "C:\Users\ggesh\Downloads\運算思維桌遊設計\內容確認配對完成_20260526_2215\吹牛大王_昆蟲卡牌"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

開啟 [http://127.0.0.1:5000](http://127.0.0.1:5000)。同一台電腦測試多人時，請使用不同瀏覽器設定檔或無痕視窗，避免共用 `localStorage` token。

## API 摘要

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `POST` | `/api/rooms` | 建立房間；body: `{ "name": "房主" }` |
| `POST` | `/api/rooms/{roomId}/join` | 加入尚未開始的房間；body: `{ "name": "玩家" }` |
| `GET` | `/api/rooms/{roomId}/state` | 取得依 token 過濾的房間狀態 |
| `POST` | `/api/rooms/{roomId}/start` | 房主開始遊戲 |
| `POST` | `/api/rooms/{roomId}/draw` | 當回合描述者抽牌 |
| `POST` | `/api/rooms/{roomId}/claim` | 描述者宣稱；body: `{ "claim": "蝴蝶" }` |
| `POST` | `/api/rooms/{roomId}/guess` | 判斷者決定；body: `{ "believe": true }` |

建立與加入 API 回傳 `roomId`、`token` 及已過濾的 `state`。`token` 應視為私密登入憑證，不可顯示在共享畫面或公開紀錄中。

## Smoke Test

```powershell
node --check script.js
python -m py_compile app.py smoke_test.py
python smoke_test.py
```

`smoke_test.py` 會建立多個房間與四名玩家，驗證未登入讀取被拒、非指定角色不能操作，以及第二名玩家無法從狀態回應取得描述者的未揭示真卡或手牌。

## 部署注意事項

```powershell
python -m pip install -r requirements.txt
$env:PORT = "5000"
python app.py
```

目前房間資料保存在伺服器程序記憶體中，適合課堂或單一實例部署。重新啟動程序會清空房間；使用多 worker 或水平擴充時，需先將房間與 token 對應狀態搬到共享資料庫或 Redis，並維持相同的狀態過濾規則。

WSGI 平台可使用：

```python
from app import create_flask_app

application = create_flask_app()
```
