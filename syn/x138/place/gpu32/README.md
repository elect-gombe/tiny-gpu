# 32スレッド＋DDR3版（GW5AST-138 version C）の配置をGPUで作る

`../gpu/place` の配置プログラム（16スレッド用）を書き換えて、32スレッド版の回路に使う。`../gpu/data/gpu16.tar.xz` と違い、入力は回路から作り直せる。

| ファイル | 役割 |
|---|---|
| `export138.py` | 合成結果から、GPU配置の入力（配列の一式）を作る |
| `gw5a.py` | `../gpu/place` の `gmsa.cs` `gmods.cs` `gstaeng.cs` を、この回路向けに書き換える |
| `run138.ps1` | GPUで配置を1回計算する |

## このフォルダに入っていないもの

- 回路の合成結果（ネットリスト）。公開しない。
- CPU配置プログラムの `export.py` `sta.py` `slots.py`（32スレッド版のもの）。`../export.py` は古い版で、そのままでは使えない。

## 手順

`TOOLS` は上の3本があるフォルダ、`NL` は `export.py` が書いた配置の入力（横に `NL.names`）、`START.pl` は開始位置。

    python3 gw5a.py ../gpu/place src 14
    csc /o+ /unsafe /platform:x64 /out:gp138.exe src\*.cs
    SWAP=1 SHR=14 LEFT=3 WIRE=1 HARD=10 CROSS=20 CROSS_FROM='/rqc[' python3 export138.py TOOLS net.vg NL START.pl in
    powershell -File run138.ps1 -Exe .\gp138.exe -In in -Out out.pl
    powershell -File run138.ps1 -Exe .\gp138.exe -In in -Out out2.pl -Init out.pl    # 前の結果から続ける

`export138.py` はLinux（WSL）のPython、`csc` と `run138.ps1` はWindowsで動かした。GPUはGTX 1660。

その後は `slots.py` でセルの位置（`INS_LOC`）にして、Gowin V1.9.12.04で配線する。

- `LOC_RESERVE` の行は消す。付けると配線が遅くなり、結果も悪くなった。
- DDR3の制御装置（暗号化されたまま）は、位置を指定せず `GROUP` で左側の範囲に入れる。

## 結果（Gowinのタイミング解析。実機では試していない）

| MHz | clk_gpu | clk_ddr | clk_rf | セットアップ違反 |
|---|---|---|---|---|
| 目標 | 50 | 100 | 100 | 0 |
| CPU配置 | 36.5 | 52.0 | 103.0 | 多数 |
| GPU配置 | 49.9 | 95.4 | 124.6 | 229 |
| GPU配置＋DDR3側のFF 5個の位置指定 | 52.1 | 104.3 | 112.6 | 0 |

- 最後の行は1回の結果。Gowinは入力を少し変えるだけで数MHz動く。
- ホールド違反はどれも0。
- clk_rfの最小パルス幅の違反（約 −0.86 ns）は、CPU配置を含むすべてに出る。実機で問題になるかは分かっていない。
- 制御装置を小さい設計で単体配線すると100 MHzを満たした。その位置を約8,000セル固定する方法は、GPU側の配線が長くなり、うまくいくか未確認。
