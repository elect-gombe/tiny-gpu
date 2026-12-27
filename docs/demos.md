# デモ (Tang Nano 20K, 640x480)

チップ上の RISC-V と GPU だけで動くデモです。ホストもデータも要りません。題材は [three.js の examples](https://threejs.org/examples/) を参考にしました (コードは使っていません)。

| デモ | 内容 | 参考にした例 | 実機の速度 |
|---|---|---|---|
| `knot` | 床の上で回る結び目形の立体。映り込みのある質感 | `webgl_materials_matcap` | 30 コマ/秒 |
| `terrain` | 丘と湖の上を飛ぶ | `webgl_geometry_terrain` | 30 コマ/秒 |
| `waves` | 波打つ球の群れ | `webgl_points_waves` | 30 コマ/秒 |
| `julia` | 形を変えるジュリア集合。GPU が全画素を毎コマ計算 (320x240 を 2 倍で表示) | (フラクタルのシェーダ) | 9.3 コマ/秒 |
| `mandel` | マンデルブロ集合の「タツノオトシゴの谷」へ約 430 倍まで拡大して戻る。GPU が全画素を毎コマ計算 (320x240 を 2 倍で表示) | (フラクタルのシェーダ) | 1.8〜10 コマ/秒 |
| `cubes` | 跳ねて衝突する立方体 ([cpu-guide.md](cpu-guide.md) の 7 節) | | 30 コマ/秒 |

| ![knot](images/demo_knot.png) | ![terrain](images/demo_terrain.png) |
|---|---|
| ![waves](images/demo_waves.png) | ![julia](images/demo_julia.png) |
| ![mandel](images/demo_mandel.png) | |

5 つとも、実機の画面の 1 コマが PC のモデルと全画素で一致しました (2026-12-27、深さが同じになる数画素を除く)。

## 動かす

シリアルのローダを入れた回路 ([cpu-guide.md](cpu-guide.md) の 5 節) を SRAM に読み込んでから実行します。デモのローダは **16 KB 受け取る版** です (`build` が作る `bootserw.hex`)。`cubes.py` のローダ (8 KB) とは別なので、ネットリストをこれに差し替えて配置配線します。

```bash
python3 syn/host/mcu/demos/demo.py build knot syn/build/knot
```

```bash
python3 syn/host/mcu/demos/demo.py board knot syn/build/knot /dev/cu.usbserial-XXXX
```

`board` はプログラムを送り、速さを測り、画面の 1 コマを受け取ってモデルと比べます。`model` はPCだけで絵を作ります。

```bash
python3 syn/host/mcu/demos/demo.py model knot syn/build/knot 40
```

フラッシュからの単体起動には、まだ対応していません。

## 速さの内訳

描画の 3 つは、三角形の準備 (頂点の変換、平面の式、記録の作成) を GPU のコンピュートシェーダで行います。以前は CPU で作っていて CPU が律速でした。

| デモ | CPU で準備していた時 | GPU で準備 (今) | 1 コマの CPU の時間: 前 → 今 (エミュレータ) |
|---|---|---|---|
| `knot` | 15.0 コマ/秒 | 30 コマ/秒 | 58 ms → 10 ms |
| `terrain` | 10.0 コマ/秒 | 30 コマ/秒 | 87 ms → 8 ms |
| `waves` | 14.5 コマ/秒 | 30 コマ/秒 | 65 ms → 1 ms 未満 |

30 コマ/秒は表示の上限です (画面の切り替えを待つので、1 コマが 33 ms に収まっているという意味で、余裕の大きさは分かりません)。GPU の描画だけの時間は、移す前の測定で `knot` 16 ms、`terrain` 18 ms、`waves` 11 ms でした。

CPU の内訳はエミュレータ ([`rvprof.c`](../syn/host/mcu/rvprof.c)) で取ります。メモリの待ちは固定の値 (行の読み込み 20、書き戻し +14 サイクル) にしていて、GPU の終了を待つ時間と、GPU との取り合いは含みません。

```bash
python3 syn/host/mcu/demos/demo.py prof terrain syn/build/terrain
```

### `julia` と `mandel` (GPU が律速)

同じコマを繰り返し、画面の切り替えを待たずに測った値です (2026-12-27)。回数は PC で数えました。「発行」はサイクルのうち命令を 1 つ出せた割合で、FP はそのうち FP の命令の分です (FP ユニットは 1 サイクルに 1 命令まで受け取れます)。

| コマ | コマ/秒 | 1 画素の繰り返し | ループ中に働いているレーン | 発行 | FP |
|---|---|---|---|---|---|
| `julia` 0 | 20.0 | 2.5 | 98% | 42% | 22% |
| `julia` 64 / 192 | 12.0 | 5.9 | 80% | 49% | 29% |
| `julia` 128 | 6.7 | 18.6 | 95% | 63% | 39% |
| `mandel` 0 (全体) | 10.0 | 4.1 | 70% | 42% | 26% |
| `mandel` 160 | 5.0 | 20.6 | 83% | 61% | 39% |
| `mandel` 270 (谷の奥) | 1.8 | 78.4 | 94% | 66% | 42% |

演算器は使い切っていません。一番重いコマでも、サイクルの約 1/3 は命令を出せていません。ループは前の結果を使う計算の連なりで、ワープは 4 つだけなので、結果を待つ間が埋まらないのが主な理由と考えています (内訳は測っていません)。

## 仕組み

### 描画の 3 つ (`knot` `terrain` `waves`)

ピクセルシェーダは 3 つで共通です ([`knot_ps.s`](../syn/host/mcu/demos/knot_ps.s)、8 命令)。深さと、テクスチャの中の位置 (u, v) を平面の式で作り、テクスチャを 1 回読みます。見え方の違いは、テクスチャと u, v の決め方で決まります。

- **knot:** u, v は面の向きです。テクスチャは光の当たった球の絵で、拡散光、ハイライト、縁の光がシェーダの計算なしで付きます。
- **terrain:** u は地面の種類と明るさ、v は遠さです。遠くは空の色に溶けます。
- **waves:** 球は目の方を向いた六角形で、球の絵を貼ります。

三角形の記録は、毎コマ GPU のコンピュートシェーダが SDRAM に作り、続けてラスタモードで描きます。CPU はフレームごとのデータと定数を渡します。起動の仕組みは [`gpusetup.h`](../syn/host/mcu/demos/gpusetup.h)、テクスチャと描画の設定は [`raster.h`](../syn/host/mcu/demos/raster.h) です。

| デモ | コンピュートシェーダ | CPU がすること |
|---|---|---|
| `knot` | [`knot_vs.s`](../syn/host/mcu/demos/knot_vs.s) (頂点 1 個 = 1 スレッド) → [`knot_setup.s`](../syn/host/mcu/demos/knot_setup.s) (四角形 1 個 = 1 スレッド) | 回転の行列を作る。床の 64 組の記録を作る |
| `terrain` | [`terrain_vs.s`](../syn/host/mcu/demos/terrain_vs.s) (格子の点) → [`terrain_setup.s`](../syn/host/mcu/demos/terrain_setup.s) (四角形) | 地面の高さと水の揺れを作る |
| `waves` | [`waves_vs.s`](../syn/host/mcu/demos/waves_vs.s) (球の上半分か下半分 = 1 スレッド。2 回起動) | 波と回転の定数を作る |

描かない組 (裏向き、画面の外) は「行なし」の語にします。分岐は使わず `CMOV` で選びます。回路は変えていません。モデルはコンピュートシェーダも命令の単位で実行するので、記録の作り方を含めて実機と画素が一致することを確かめられます。

### `julia`

1 スレッドが 1 画素を受け持ち、最大 64 回の繰り返しを浮動小数点で計算します。終わる回数はスレッドごとに違うので、分岐と合流 (`BZ` / `JOIN`) を使います。CPU は 1 行につき 1 回の起動を、240 個の記述子として並べるだけです。

### `mandel`

[`julia.c`](../syn/host/mcu/demos/julia.c) を `MANDEL` 付きでコンパイルします。シェーダ ([`mandel.s`](../syn/host/mcu/demos/mandel.s)) はループが同じで、始めの値と c が画素の位置になります。繰り返しは最大 128 回です。中央のハート形と左の丸の中の点は、ループの前の式で判定して飛ばします (全体の絵で 1.8 → 7.1 コマ/秒)。FP は仮数 18 ビットなので、拡大は約 430 倍で止めて戻ります。
