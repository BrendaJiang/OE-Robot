# 易盘点 × 飞书多维表格 — 资产派发插件

## 整体架构

```
飞书多维表格插件 (前端 index.html)
        │  POST /dispatch
        ▼
后端代理服务 (Python FastAPI / backend/main.py)
        │  Open API
        ▼
易盘点 openapi.epandian.com
```

插件前端运行在飞书浏览器内，由于易盘点 Open API 不支持 CORS，
所有 API 调用必须经过后端代理。

---

## 第一步：获取易盘点 AppId / AppSecret

1. 登录易盘点管理后台 → **系统管理 → 系统对接 → 开放平台 → 开发者账号管理**
2. 创建或查看已有的开发者账号，复制 `appId` 和 `appSecret`

---

## 第二步：部署后端代理

### 方式 A：本地运行（测试用）

```bash
cd backend
pip install -r requirements.txt

# 设置环境变量（或复制 .env.example 为 .env 后修改）
export EPANDIAN_APP_ID=你的AppId
export EPANDIAN_APP_SECRET=你的AppSecret

uvicorn main:app --host 0.0.0.0 --port 8000
```

> 本地运行时飞书插件需能访问该地址（内网穿透工具如 ngrok 可用于开发测试）

### 方式 B：Docker 部署（推荐生产）

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

```bash
docker build -t epandian-proxy .
docker run -d -p 8000:8000 \
  -e EPANDIAN_APP_ID=你的AppId \
  -e EPANDIAN_APP_SECRET=你的AppSecret \
  epandian-proxy
```

---

## 第三步：安装飞书插件

1. 打开飞书多维表格
2. 右上角 **插件** → **开发者工具** → **新建插件**
3. 选择「自定义扩展」或「从本地文件」，上传 `frontend/index.html`
4. 确认插件有权限读写表格字段

---

## 第四步：使用插件

1. 在插件面板的「后端地址」框填入你的代理服务地址，例如 `http://192.168.1.10:8000`
2. 点击 **开始派发（所有行）** 或先选中部分行后点击 **仅选中行**
3. 下方日志实时展示每行处理结果
4. 处理完成后，**管理员确认**列自动回写结果

---

## 回写规则

| 派发结果 | 回写内容 | 触发条件 |
|---|---|---|
| 已派发 | 已派发 | 单据状态已完成 + 资产状态空闲，派发成功 |
| 单据待审批 | 单据待审批 | 未找到申请单，或单据状态非已完成 |
| 资产状态异常 | 资产状态异常 | 资产状态非空闲，或资产编号不存在 |

---

## 关键配置说明

### 单据"已完成"状态码

文件 `backend/main.py`：
```python
COMPLETED_STATUSES = {6, 15}
```
已通过实测确认：该账号环境下 `signStatus=6` 和 `signStatus=15` 均为"已完成"。

### 飞书列名

文件 `frontend/index.html` 第 83-85 行：
```js
const COL_APPLICANT  = "提交人";
const COL_ASSET_CODE = "资产编号识别";
const COL_CONFIRM    = "管理员确认";
```
如列名不同，修改这三个常量即可。
