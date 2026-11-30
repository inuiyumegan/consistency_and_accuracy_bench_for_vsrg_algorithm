# xdc1 接入说明（本地，未提交）

上游: https://github.com/TheBagelOfMan/xdc1 (MIT, TheBagelOfMan)
源码: `xdc1.cpp` 单文件 C++17，输出 JSON `{"rating": ...}`（适配器认 `rating` 键）。

## 一次性接入

```sh
g++ -O2 -std=c++17 xdc1.cpp -o xdc1
g++ -O2 -std=c++17 _cab_bridge.cpp -o _cab_bridge   # 需要同目录下 xdc1.cpp
```

`_cab_bridge.cpp` 用 `#define XDC1_NO_MAIN` 复用上游库接口，实现 CAB-VA 6.2 节的
常驻服务协议，避免每张谱面的进程启动开销污染 SP 维度。

## 跑标准测试

```sh
PYTHON=/usr/bin/python3 ./cab_run.sh run \
  -a cli \
  --cmd "$PWD/<path>/xdc1 {input}" \
  --server-cmd "$PWD/<path>/_cab_bridge" \
  --algo-name xdc1 --scale non-nd -m standard -w 4 \
  -o results_xdc1_standard
```

## 踩过的坑

1. **中文路径**：适配器用 `json.dumps` 发请求，非 ASCII 会写成 `\u9879\u76ee`。
   最初版桥接直接按原文取字符串，导致 /home/inui/项目/... 下 856 张谱面全部
   "cannot open"。必须完整反转义（含 UTF-16 代用对）。
2. **算法无原生 ND 标尺**输出的是自有 rating（~10–100），必须 `--scale non-nd`
   走 PAVA 校准。不要用 `--scale nd`，那会关掉校准直接比数。
