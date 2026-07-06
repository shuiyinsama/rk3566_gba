# config

这里放项目配置模板和本机/板端运行参数示例。

- `rk3566-gba.env.example`：GBA 验证常用环境变量模板。

个人机器上的真实配置不要直接提交。可以复制模板为本地文件，例如：

```bash
cp config/rk3566-gba.env.example config/rk3566-gba.env.local
```

`.gitignore` 会忽略 `*.local`、`*.local.*` 和 `local.*`，避免把个人 IP、路径或实验参数误提交。
