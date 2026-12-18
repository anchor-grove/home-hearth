本意是为了有朋友们想要一起部署所以公开，并没有检查记录，不过有些人真的很无聊，偷偷看我不在意，舞到我前面来了那都别看了^ ^

A quiet house rebuilt on stronger bones. Some people really do have too much time on their hands.

---

## 这是什么

一个自己搭的私人对话前端 —— 后端、前端、模型调用三层分开写，一个文件只管一件事。

## 目录

| 目录 | 装什么 |
| --- | --- |
| `web/` | 浏览器那一层。页面、样式、脚本，各自成文件 |
| `backend/` | 服务端。接口、存消息、转发 |
| `brain/` | 模型那一层。上下文怎么拼、工具怎么接 |
| `examples/` | 配好的样板。复制一份改改就能跑 |

## 跑起来

需要 Python 3.11+、Node 18+。

```bash
cp examples/.env.example .env      # 填上自己的地址和密钥
pip install -r requirements.txt
```

## 部署

自己找台机器，把 `.env` 填好，前面挂个反代就行。

## 这里不放什么

密钥、对话记录、任何跟具体哪台机器位置有关的东西 —— 一件都不放。真要放，在自己那份里放，别提交。

## 许可

还没定。
