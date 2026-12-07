# 提交到资料库云端页面

看板的线上载体是资料库的一个 `html-artifact` 页面，产物两个文件：`index.html`（渲染）
与 `data.js`（数据）。周度更新只动 `data.js`。

## 编辑事务三步

`scripts/publish.py` 已封装，手工排查时按这个顺序：

```bash
LIB="/Applications/WorkBuddy.app/Contents/Resources/app.asar.unpacked/resources/plugins/workbuddy-builtin/skills/library/page"

# 1. 准备：拿 work_dir + baseVersion（同时做版本并发校验）
python3 "$LIB/prepare_page_edit.py" --node-id <NODE> --path data.js
# 输出 KS_PAGE_EDIT_PREPARED {"transactionId":...,"baseVersion":...,"work_dir":...}

# 2. 把本地文件复制到 work_dir 的同名路径（这一步容易漏）

# 3. 先自检，再提交
python3 "$LIB/finalize_page_edit.py" --check-only --work-dir <WORK> --path data.js
python3 "$LIB/finalize_page_edit.py" --work-dir <WORK> --path data.js --message "周度更新 <as_of>"
```

## 常见返回

| 返回 | 含义 | 处理 |
|---|---|---|
| `{"error": "产物没有变化: data.js"}` | 本地与云端逐字节相同 | 正常，无需提交；说明取数结果没变或没落盘 |
| `baseVersion` 与预期不符 | 有人/别的会话改过 | 重新 prepare，不要在旧 work_dir 上提交 |
| `finalize` 报 schema / 校验错 | 产物结构不合规 | 看 `--check-only` 报的具体路径，别直接带 `--message` 硬提 |

`publish.py` 把「产物没有变化」当成功退出（幂等），其余 `{"error": ...}` 一律中止。

## 版本与发布是两件事

- **提交**（finalize）= 页面版本 +1，**你看到的编辑态链接立刻更新**。
- **发布**（publish）= 生成对外可访问的分享链接。**未发布的页面只有自己能看到**。

因此：只想让看板保持最新，提交就够了；要让别人也能看，才需要发布。
发布是外发动作，**除非用户明确要求，不要自动发布**——发布后内容会暴露给持有链接的人。

## 校验提交结果

提交后至少确认两点：

1. `finalize` 返回的版本号等于 `baseVersion + 1`。
2. 打开 `https://www.workbuddy.cn/space/d/<NODE>`，看头部 `as_of` 是否已是新日期。

只提交 `data.js` 时，`index.html` 不会变——如果页面显示的数字没更新，先怀疑浏览器缓存，
再怀疑提交是否真的落到了同一个产物路径（`--path` 必须与产物名完全一致）。
