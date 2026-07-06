# build

这里是本地构建产物目录。

常见子目录：

- `build/debug/`：CMake debug preset 生成目录。
- `build/manual/`：临时手动构建输出。

构建产物不提交到仓库，只保留本说明文件。需要重新生成时运行：

```bash
cmake --preset debug
cmake --build --preset debug
ctest --preset debug
```
