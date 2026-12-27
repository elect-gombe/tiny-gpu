# デモ (Tang Nano 20K, 640x480)

チップ上の RISC-V と GPU だけで動くデモです。ホストもデータも要りません。題材は [three.js の examples](https://threejs.org/examples/) を参考にしました (コードは使っていません)。

| デモ | 内容 | 参考にした例 | 実機の速度 |
|---|---|---|---|
| `knot` | 床の上で回る結び目形の立体。映り込みのある質感 | `webgl_materials_matcap` | 30 コマ/秒 |
| `terrain` | 丘と湖の上を飛ぶ | `webgl_geometry_terrain` | 10.0 コマ/秒 |
| `waves` | 波打つ球の群れ | `webgl_points_waves` | 14.5 コマ/秒 |
| `julia` | 形を変えるジュリア集合。GPU が全画素を毎コマ計算 (320x240 を 2 倍で表示) | (フラクタルのシェーダ) | 9.3 コマ/秒 |
| `cubes` | 跳ねて衝突する立方体 ([cpu-guide.md](cpu-guide.md) の 7 節) | | 30 コマ/秒 |

| ![knot](images/demo_knot.png) | ![terrain](images/demo_terrain.png) |
|---|---|
| ![waves](images/demo_waves.png) | ![julia](images/demo_julia.png) |

4 つとも、実機の画面の 1 コマが PC のモデルと全画素で一致しました (2026-12-27、深さが同じになる数画素を除く)。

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

`terrain` と `waves` は **CPU が律速** です。`knot` も同じでしたが、三角形の準備を GPU に移して 15 から 30 コマ/秒になりました。下は、移す前の実機で CPU の処理だけ、GPU の描画だけを回した時の、1 コマの時間です (2026-12-27)。

| デモ | CPU だけ (実機) | CPU (エミュレータ) | GPU だけ (実機) | 三角形の組 |
|---|---|---|---|---|
| `knot` (移す前) | 58 ms | 58 ms | 16 ms | 464 |
| `terrain` | 89 ms | 87 ms | 18 ms | 526 |
| `waves` | 63 ms | 65 ms | 11 ms | 854 |

CPU の内訳はエミュレータ ([`rvprof.c`](../syn/host/mcu/rvprof.c)) で取ります。

| | `knot` | `terrain` | `waves` |
|---|---|---|---|
| 命令数 (100 万) | 1.95 | 2.30 | 1.71 |
| 1 命令あたりのサイクル | 1.87 | 2.37 | 2.39 |
| キャッシュミス (命令 / データ、千回) | 23 / 16 | 54 / 41 | 44 / 23 |
| 割り算と float 化 (`udiv` `recip` `over` `clz` `itof` `planes`) | 約 66% | 約 54% | 約 36% |

`waves` の残りは球の記録を作る `ball` (31%) と `put_pair` (12%) が大きい部分です。

移した後の `knot` の CPU は 1 コマ 11 ms (エミュレータ) で、床の 64 組を作る時間がほとんどです。GPU の準備の計算と同時に行います。

```bash
python3 syn/host/mcu/demos/demo.py prof terrain syn/build/terrain
```

```bash
python3 syn/host/mcu/demos/demo.py bench terrain syn/build/terrain /dev/cu.usbserial-XXXX 回路.fs
```

エミュレータはメモリの待ちを固定の値 (行の読み込み 20、書き戻し +14 サイクル) にしています。GPU と同時に動くときの取り合いは含みません。

## 仕組み

### 描画の 3 つ (`knot` `terrain` `waves`)

ピクセルシェーダは 3 つで共通です ([`knot_ps.s`](../syn/host/mcu/demos/knot_ps.s)、8 命令)。深さと、テクスチャの中の位置 (u, v) を平面の式で作り、テクスチャを 1 回読みます。見え方の違いは、CPU が作るテクスチャと u, v で決まります。

- **knot:** u, v は面の向きです。テクスチャは光の当たった球の絵で、拡散光、ハイライト、縁の光がシェーダの計算なしで付きます。
- **terrain:** u は地面の種類と明るさ、v は遠さです。遠くは空の色に溶けます。
- **waves:** 球は目の方を向いた六角形で、球の絵を貼ります。

CPU 側の共通部分は [`raster.h`](../syn/host/mcu/demos/raster.h) です。三角形の平面の式は、面積の逆数を 1 回だけ求めて掛け算で作ります。

### `knot` の三角形の準備 (GPU)

CPU は 1 コマに回転の行列を渡すだけで、512 組の記録は GPU が作ります。

1. [`knot_vs.s`](../syn/host/mcu/demos/knot_vs.s): 頂点 1 個を 1 スレッドで変換します (回転、投影、テクスチャの位置)。
2. [`knot_setup.s`](../syn/host/mcu/demos/knot_setup.s): 四角形 1 個を 1 スレッドで、記録 (平面の式、角の座標) と y テーブルの語にします。描かない組 (裏向き、画面の外) は「行なし」の語にします。分岐は使わず `CMOV` で選びます。
3. 続けてラスタモードに切り替えて描きます。

回路は変えていません。モデルはこの 2 本も命令の単位で実行するので、記録の作り方を含めて実機と画素が一致することを確かめられます。

### `julia`

1 スレッドが 1 画素を受け持ち、最大 64 回の繰り返しを浮動小数点で計算します。終わる回数はスレッドごとに違うので、分岐と合流 (`BZ` / `JOIN`) を使います。CPU は 1 行につき 1 回の起動を、240 個の記述子として並べるだけです。
