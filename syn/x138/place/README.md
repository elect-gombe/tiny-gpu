# 16スレッド版の配置（GW5AST-138 version C）

Gowinの配置に任せると16レーンがチップ全体に散り、配線しきれない。大まかな場所を`anneal.cpp`で決め、細かい配置と配線はGowinに任せる。

| ファイル | 役割 |
|---|---|
| `anneal.cpp` | 焼きなましの配置。窓に分けて並列に最適化する |
| `groute.cpp` | 簡易配線。全部の線が通るかを調べる |
| `export.py` | 合成結果を読む。配置後に、入口を塞がれたレジスタを数える |
| `emit.py` | 位置指定をGowinの形式で書き出す |
| `run.sh` | 全体を順に実行（Gowinが必要） |

`data/`（gzip）: `net.vg` 合成済みの回路、`n`と`n.names` 配置の入力、`n.pl` fp6の自作配置、`fp6.db` それをGowinが整えた配置、`vw14.pl` 縦の重み1.4で15秒計算した配置。

## 準備と実行

    cd syn/x138/place && (cd data && sha256sum -c SHA256SUMS) && gunzip -k data/*.gz
    g++ -std=c++17 -O3 -march=native -ffast-math -pthread -o anneal anneal.cpp
    g++ -std=c++17 -O3 -march=native -o groute groute.cpp
    VW=1 NT=4  T0=8 ./anneal data/n out4.pl  18 5 5 60
    VW=1 NT=32 T0=8 ./anneal data/n out32.pl 18 5 5 60
    ./groute data/n out32.pl 26 15 12 out.map
    START=out32.pl PUSH=out.map VW=1.4 NT=32 T0=1.5 ./anneal data/n next.pl 8 4.5 4.5 60

引数は 入力、出力、秒数、1マスのLUTの目安、レジスタの目安、配線需要の目安。環境変数は`anneal.cpp`の先頭にある。

## 基準値（Apple M1、4スレッド、裏でGowinが1本動作中、VW=1）

| 秒 | 目安の枠 | 配線の合計 |
|---|---|---|
| 18 | 5 | 441.8千 |
| 18 | 4.5 | 452.0千 |

乱数の種は固定だが、スレッドの進み方で結果は少し変わる。何回か測って比べる。

全部の線を通すのに要る配線の最低本数（横/縦、Gowinが整えた配置、`groute.cpp`で片方ずつ測定）: 配線できた8スレッド版 42/35、失敗した16スレッド版 66/44、fp6 35/30（配線の結果待ち）。

GPUでの配置、自作の配線と検査は [`gpu/`](gpu/README.md)。

32スレッド＋DDR3版のGPU配置は [`gpu32/`](gpu32/README.md)。
