# GPUでの配置と、自作の配線・検査・書き出し（GW5AST-138 version C）

`../anneal.cpp` の続き。GPU（OpenCL）で配置し、配線・タイミング計算・動作の検査・`.fs` の書き出しまで自作のプログラムで行う。入力の回路は `../data/net.vg.gz` と同じもの。

Windows 10 + WSL（Ubuntu と Ubuntu-24.04）で使っていた作業用のプログラムを集め、読めるように整理したもの。**GPUの配置からGowinの配線までは、このフォルダだけで動かせる**（次の「使い方」。ただし新しく作った配置の配線は、まだ通せていない。「動かして確かめたこと」）。自作の配線・検査・`.fs` の書き出しは、別に用意するデータが要り、このフォルダだけでは動かない（「足りないもの」）。20K用は `syn/gw2a/place/`。

## 使い方: 配置からGowinの配線まで（16スレッド）

要るもの: Windows 10、OpenCLが動くGPU、WSL（Ubuntu-24.04とUbuntu、Python 3）、Gowin V1.9.12.04。Gowinが別の場所にあるときは `$env:GOWIN` に `gw_sh.exe` の場所を入れる。

PowerShellで、このフォルダ（`gpu/`）から。

```powershell
wsl -d Ubuntu-24.04 -- bash place/setup.sh      # 入力データを広げる
.\place\gmmake.ps1                              # コンパイル
.\place\hot.ps1 60 300 1 a                      # GPUで配置: 始めの温度、秒数、種、名前
wsl -d Ubuntu-24.04 -- bash slots/newpl.sh a    # スロットを決める -> w3d/a.cst
.\gowin\gwtry2.ps1 a a                          # Gowinで配線: 配置の名前、出力の名前（gw\a）。1時間ほどかかることがある
```

入力データ `data/gpu16.tar.xz` は16スレッドの回路（`../data/net.vg.gz`）専用。**回路を変えたときに作り直すプログラムは、ここには入っていない。**

## 結果

自作の配置を固定し、Gowin V1.9.12.04 が配線した結果。セットアップ・ホールドとも違反0。

| | 16スレッド | 8スレッド |
|---|---|---|
| 違反0で通った目標 | 17.0 ns（58.8 MHz） | 17.6 ns（56.8 MHz） |
| 配置（`data/`） | `c16.x.cst.gz` | `c8.x.cst.gz` |
| 回路 | `../data/net.vg.gz` | `data/c8.net.vg.gz` |
| `route_option` | 0 | 2（0ではGowinが「未配線0」のエラーで止まった） |

上の配置から700個ほどのセルをさらに動かし、配線も自作で行った結果。**Gowinの確認は受けていない**自作のプログラムの値（50 MHz）。

| | 16スレッド | 8スレッド |
|---|---|---|
| セットアップの余裕 | +5.581 ns | +4.986 ns |
| ホールドの余裕 | +0.164 ns | +0.164 ns |
| パルス幅の余裕 | +0.105 ns | +0.119 ns |
| `.fs` の検査の不合格 | 0 | 0 |

- **使えるのは約51 MHzまで。**レジスタファイルの2倍速クロックのパルス幅で決まる。`x138.sdc` の書き方によってはGowinのレポートに出ない。
- 実機では試していない。動作の検査は乱数の状態と入力で1,200クロック。実際のプログラムは流していない。
- ピンは `clk` だけが決まっている。ほかの7本を決めるまで、作った `.fs` は書き込まないこと。

Gowinでの作り直し: 1つのフォルダに、回路を `net.vg`、配置を `x.cst`、`data/c16.x138.sdc` か `data/c8.x138.sdc` を `x138.sdc` という名前で置き、`data/run.tcl` を入れて `gw_sh run.tcl`。8スレッド版は `run.tcl` の `route_option` を2にする。16スレッド版は約22分、8スレッド版は約12分かかった。

![温度を上げ下げして実際に配線した結果](images/updown_routes.png)

図は、最終版の1つ前の段階（16スレッド版、最良 +5.48 ns）。配置の途中経過は `images/updown_stages.png`。

## 流れ

| 段階 | プログラム |
|---|---|
| GPUの配置 | `place/`。`gmmake.ps1` でコンパイル、`hot.ps1` で1回の冷却、`cyc.ps1` で温度の上げ下げ |
| スロットの割り当て | `slots/newpl.sh`（1つ分は `pl1n.sh`） |
| 配線 | `route/`。準備は `newpl2.sh`、配線は `r3m.sh`（種を変えて何本か）、`jr.ps1` が配置をいくつかまとめて配線して比べる |
| Gowin用の配置ファイル | `gowin/mkcst4.py`（16スレッド）、`gowin/mkcst8.py`（どちらも。16スレッドの配置で同じ行が出ることを毎回確かめる） |
| Gowinの実行と要約 | `gowin/gwtry2.ps1`（中で `gwrun2.ps1` と `trsum.py`） |
| 検査 | `route/all1.sh`（配線、タイミング、動作の検査の回路）、`sim/gsall.sh`（動作の検査）、`slots/slotrule.py`（配置の規則） |
| `.fs` の書き出しと検査 | `bitstream/mkfs.ps1` がまとめて実行。中身は `route/own1.sh` `bitstream/fsmprep.sh` `bitstream/fsall.sh` |

## フォルダ

作業用のデータ（`rt/` 配線、`gw/` Gowinの実行、`w3d/` 配置、`gs/` 動作の検査の回路、`gsta16/` `gsta8/` など）は、プログラムのフォルダではなく、この `gpu/` の直下に置く。シェルは `lib/env.sh`、PowerShellは `lib/env.ps1` を読んで、ここを作業フォルダにする。使い方は、どのファイルも先頭のコメントにある。

**`place/`** GPUの配置

| ファイル | 内容 |
|---|---|
| `gmsa.cs` | 配置の本体。焼きなましをOpenCLで行う。実行ファイルは `gstasa.exe` |
| `gstaeng.cs` | 配置の途中で使う、GPUのタイミング計算 |
| `gmods.cs` | 同じ形のモジュールの入れ替えなど、まとめて動かす手 |
| `setup.sh` | 入力データを広げる |
| `gmmake.ps1` `hot.ps1` `cyc.ps1` `gturn.ps1` | コンパイル、1回の冷却、温度の上げ下げ、GPUの順番待ち |

**`slots/`** タイルの中のスロット

| ファイル | 内容 |
|---|---|
| `slotcst.py` | 全セルのスロットを決めて、Gowin用の配置ファイルにする |
| `slotrule.py` `sr1.py` | スロットの規則の検査、2つの配置での比較 |
| `mkdb.py` `mvdb.py` `dbcmp.py` `basepos.py` | Gowinの配置表（`.db`）を作る、セルを動かす、比べる、元の表を書き出す |
| `slots.py` `slotcheck.py` | Gowin自身のスロットの使い方、Gowinがスロットを守ったか |
| `newpl.sh` `pl1n.sh` | 配置からスロットまで。`w3d/f4.pos`（`basepos.py`）があれば `.db` も作る |

**`route/`** 配線

| ファイル | 内容 |
|---|---|
| `rroute3.cpp` `rtime.h` `rmove.h` | 配線の本体、配線中のタイミング計算、セルを動かす改善。`r3m.sh` がコンパイルする |
| `rexport2.py` | 配線するネットの一覧を作る |
| `rtx.py` | 配線プログラムに渡す遅延と、動かせるセルの表を作る |
| `fixadd.py` `row1.py` | 加算器の入力を `D` に決める、一番上の行を使わせない |
| `rcheck.py` | 配線の検査。Apiculaのスイッチの一覧だけを使う |
| `reorder.py` | 配線の結果を、作り直したネットの一覧の順に並べる |
| `newpl2.sh` `pl2n.sh` `rtx2.sh` `own1.sh` | 配線の準備。`own1.sh` はGowinの配置から |
| `r3m.sh` `jr.ps1` `v2.sh` | 種を変えて配線、配置をまとめて配線、結果の取り出し |
| `all1.sh` `vm.sh` | 配線の検査一式、動かした後の設計を計算し直して検査 |

**`timing/`** タイミング計算

| ファイル | 内容 |
|---|---|
| `sta.py` | 回路全体のセットアップとホールド |
| `tm8.py` `tm9.py` | 設計（セル、配置、配線）とGowinのレポートを、`sta.py` が読む形にする |
| `tmfit.py` `tm4.py` `tm10.py` `sdfcmp.py` | 遅延の表の確かめ。Gowinの経路、レポート、`.sdf` と比べる |
| `full.sh` `gwown.sh` | 自作の配線、Gowinの配線での計算一式 |

**`gowin/`** Gowinに渡す、Gowinを動かす

| ファイル | 内容 |
|---|---|
| `mkcst3.py` `mkcst4.py` `mkcst8.py` | Gowin用の配置ファイル。`gwtry2.ps1` 用、スロットを動かしたもの、設計から直接 |
| `gwtry2.ps1` `gwrun2.ps1` | Gowinの配置配線。`gwrun2.ps1` は、つながらないレジスタがあると配線の前で止める |
| `gwcheck.sh` `trsum.py` | 配置の途中の検査、結果の要約 |
| `export.py` | 回路を平らにして `../anneal.cpp` の形で書き出す |

**`sim/`** 動作の検査

| ファイル | 内容 |
|---|---|
| `gsim.cpp` | シミュレータ。元の回路と、配線または `.fs` から組み直した回路を並べて動かす |
| `gnet.py` | 配線から回路を組み直す（`.fs` からは `bitstream/fsgnet.py`） |
| `celltest.py` | セルの動きをGowinの `prim_sim.v` と比べる |
| `sim.sh` `gsall.sh` | 回路を作る、まとめて動かす |

**`bitstream/`** `.fs` を書く、確かめる

| ファイル | 内容 |
|---|---|
| `fsrw.py` `fsreg.py` | `.fs` の読み書き、レジスタの設定ビットの規則（どちらも、ほかから読み込む） |
| `letters.py` | どのピンがLUTの `A` `B` `C` `D` のどれに入るか |
| `fsprep.py` `fswrite.py` | Gowinの `.fs` から残すものを決める、自作の配線で書き出す |
| `fsfile.py` | `.fs` そのものの検査 |
| `fsdump.py` `fscheck.py` | `.fs` から回路を読み取る、元の回路と比べる |
| `fsvocab.py` `fspark.py` | Gowinの `.fs` に出てくる設定を集め、それ以外を使っていないか調べる |
| `fsproof.py` | 使ったスイッチが、Gowinの配線で確かめられたものか |
| `fsgnet.py` | `.fs` だけから動作の検査の回路を作る |
| `fssafe.py` `fsadd.py` `fsmoved.py` `fsnets.py` | 動かしたセル、加算器の入力、ネットの一覧の検査 |
| `rt1.py` `fslook.py` `fsalu.py` | Gowinの `.fs` の読み取りの確かめ |
| `mkfs.ps1` | 配線から `.fs` の検査まで、まとめて |
| `fsall.sh` `fsmprep.sh` `fssim.sh` `fsvoc.sh` `fsproof.sh` `proof3.sh` | 検査一式、セルを動かした設計の準備、動作の検査、設定とスイッチの一覧作り |

**`lib/`** 共通の部分

| ファイル | 内容 |
|---|---|
| `paths.py` `env.sh` `env.ps1` | フォルダの場所と環境変数 |
| `chip.py` `switches.py` | チップのデータと配線の名前、`.fs` のスイッチの読み取り |
| `netlist.py` | Gowinの回路（`.vg`）と配置表（`.db`）の読み取り |
| `design.py` `connections.py` `logic.py` | 配置配線した設計、配線が要る接続、LUTの入力と真理値表 |
| `delays.py` `setup_model.py` `hold_model.py` `analysis.py` | 配線の遅延、遅い条件と速い条件での遅延、全体の計算 |
| `circuit.py` | 動作の検査の回路 |
| `movable.py` | 配線プログラムが動かしてよいセル |

`netlist.py` には回路の数え方が2通りある。ふつうはGowinの配置表と同じ数え方（78,969セル）で、GPUの配置もこちら。`slots.py` だけは `../export.py` と同じ数え方（78,825セル）。

## 分かったこと

- 温度60から300秒かけて冷やし、最良の配置から温度5〜6の短い再加熱をすると良くなった。900秒の冷却は配線が短くなったが、余裕は伸びなかった。どれも試した数は少ない。
- 配線前の見積もりは、配線後の順位とあまり合わない。何本か配線して選ぶ。
- 加算器の入力で `B` か `D` を選べるように見えるピンは、Gowinの設定では `D` だけが読まれる（`fixadd.py`）。
- `.fs` にするには、レジスタは同じクロック・有効化・リセットの組にしか移せない（`SAFE=1`）。余裕が大きく減るので、動かし終えた配置をGowinに一度通してから、その上で配線し直す。
- 一番上の行の配線は、Gowinのファイルに使った例がないので避ける（`row1.py`）。

## 足りないもの

リポジトリに入れていないもの。

- Gowin EDA V1.9.12.04 と、その出力（`.fs`、タイミングレポート）
- [Apicula](https://github.com/YosysHQ/apicula) 0.36 のチップデータ。Ubuntu-24.04 の `~/oss/py` に置いていた
- 配線のグラフ、遅延の表など、上の2つから作った中間ファイル
- GPUの配置の入力（`data/gpu16.tar.xz`）を回路から作るプログラム。8スレッド版の入力

C++の実行ファイルは、`r3m.sh`、`gsall.sh`、`fssim.sh` が、ソースのほうが新しいときに作り直す。

## 動かして確かめたこと

gitの中身だけを新しいフォルダに書き出して、「使い方」の順に動かした。

- 準備、コンパイル、GPUの配置（75秒）、スロットの割り当て: 規則の検査は全部0。
- スロットの割り当て: 前に使った配置から、前と1バイトも違わない配置ファイルができた。
- Gowinの配線: 前に使った配置（温度の上げ下げで作ったもの）は、17.0 nsの目標でセットアップ・ホールドとも違反0（余裕 +0.001 ns、51分）。新しく作った配置は2本とも制限時間内に終わらなかった（75秒の配置は50分、300秒の配置は60分）。1回の冷却だけでは足りず、`cyc.ps1` で続けて良くしてから配線する必要がありそう。
- 自作の配線・検査・`.fs` の書き出しは、整理の後、本物のデータでは動かしていない。確かめるときは、整理前に `VERDICT` が出ている配線を1つ選び、Ubuntu-24.04で `bash bitstream/fsall.sh RUN NAME ROUTE sim` を動かして、同じ結果になるかを見る。

2026-12-25に直したこと:

- `slots/slotcst.py` は、GPUの配置とセルの番号が違う古い版だった。実際に使っていた版の番号に直した。
- `hot.ps1` が、`gmmake.ps1` の作るものと違うフォルダの実行ファイルを使っていた。
- `gwcheck.sh` `gwtry2.ps1` `mkcst3.py` が、リポジトリの外のファイルを読んでいた。

整形は次の道具で行った。

| 対象 | 道具 |
|---|---|
| C++ | `clang-format`（`.clang-format`） |
| Python | `ruff format`（`ruff.toml`） |
| C# | `csharpier`。中のOpenCLは文字列なので、`csharpier` では整わない |
