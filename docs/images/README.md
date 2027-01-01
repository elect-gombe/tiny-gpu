# 画像

このフォークの画像は、ソースから作り直せます。リポジトリの最上位で実行します。

```bash
python3 docs/images/make.py
```

名前を付けると、その分だけ作ります (`diagrams`、`cubes`、`demos`、`raster`)。

| 画像 | 内容 | 作り方と必要なもの |
|---|---|---|
| `chip138.svg` | 回路全体の接続 (138K) | `diagrams`。Python だけ |
| `core138.svg` | GPU コア、ラスタライザ、データメモリの接続 (138K) | `diagrams`。Python だけ |
| `chip.svg` | 回路全体の接続 (20K) | `diagrams`。Python だけ |
| `core.svg` | GPU コアとラスタライザの接続 (20K) | `diagrams`。Python だけ |
| `cubes.png` | 立方体デモの 95 コマ目 (640x480)。Python のモデルで描いたもの。同じコマは実機の画面と全画素で一致 | `cubes`。numpy、Pillow、cc |
| `demo_knot.png`, `demo_terrain.png`, `demo_waves.png`, `demo_julia.png`, `demo_mandel.png`, `demo_ridge.png`, `demo_spot.png`, `demo_uvknot.png` | [デモ](../demos.md)の 1 コマ。PC のモデルで描いたもの | `demos`。numpy、Pillow、cc |
| `raster_tex.png`, `raster_fog.png` | 16 ビット版の手書きシェーダを回路のシミュレーションで描いたもの (128x96 を 4 倍)。モデルと全画素が一致しないと失敗 | `raster`。Pillow、Verilator、yowasp-yosys (`.venv`) |

次の画像は作り直しの対象ではありません。

| 画像 | 内容 |
|---|---|
| `gpu.png`, `core.png`, `isa.png`, `thread.png`, `trace.png` | 元の tiny-gpu (8 ビット版) の説明図。最上位の README の英語の本文が使う |
| `speed_mmd_frame.png` | `speed.md` の記録の時の画像。モデルのデータはリポジトリにない |
