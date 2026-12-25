# GPUでの配置と、自作の配線・検査・書き出し（GW5AST-138 version C）

`../anneal.cpp` の続き。GPU（OpenCL）で配置し、配線・タイミング計算・動作の検査・`.fs` の書き出しまで自作のプログラムで行う。入力の回路は `../data/net.vg.gz` と同じもの。

Windows 10 + WSL（Ubuntu と Ubuntu-24.04）で使っていた作業用のプログラムを、そのまま集めたもの。**このフォルダだけで最初から最後まで動かした確認はしていない。**下の「足りないもの」も見ること。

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
| GPUの配置 | `gmmake.ps1`（`mkgmsa.py` が `gmsa.cs` を作り、`gmods.cs` `gstaeng.cs` と一緒にコンパイル）、`hot.ps1`（1回の冷却）、`cyc.ps1`（温度の上げ下げ） |
| 配線 | `rroute3.cpp` `rtime.h` `rmove.h`、`r3m.sh`（種を変えて何本か）、`jr.ps1`（配置をいくつか配線して比べる） |
| Gowin用の配置ファイル | `mkcst4.py`（16スレッド）、`mkcst8.py`（どちらも。16スレッドの配置で同じ行が出ることを毎回確かめる） |
| Gowinの実行と要約 | `gwrun2.ps1` `gwtry2.ps1` `trsum.py` |
| タイミング計算 | `sta.py` `tm*.py`、Gowinの `.sdf` との比較は `sdfcmp.py` |
| 検査 | `rcheck.py`（配線）、`slotrule.py` `sr1.py`（配置の規則）、`gnet.py`（動作の検査の回路を作る） |
| `.fs` の書き出しと検査 | `mkfs.ps1` がまとめて実行。中身は `own1.sh` `fsmprep.sh` `fsall.sh` と `fs*.py` |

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
- 配線のグラフ、遅延の表、GPUの配置の入力など、上の2つから作った中間ファイル
- 動作の検査のプログラム（`gsim.cpp`、`fsgsim.cpp`）はこのフォルダにあるが、実行ファイルは各自で作る
## 整理するときの注意

作業用に書いたままなので、1行に詰め込んだ所が多い（最長は `gsim.cpp` の1,760文字）。整形や改名で動かなくなる所がある。

- **`gmsa.cs` は自動生成。** `gmmake.ps1` を実行するたびに `mkgmsa.py` が `gstasa.cs` から作り直すので、直接直しても消える。
- **`mkgmsa.py` は `gstasa.cs` の文字列を探して置き換える。** 片方だけを整形すると、置き換える場所が見つからなくなる。2つ一緒に直し、できた `gmsa.cs` が同じ動きをするかを確かめる。
- **Pythonは、ほかのファイルの中身を文字列として読み、切り出して実行している。** 切り出しの目印になっている行や名前を変えると、読む側が動かなくなる。

| 読まれるファイル | 読む側 |
|---|---|
| `sta.py` | `gnet.py` `fsgnet.py` `rtx.py` `sdfcmp.py` |
| `rt1.py` | `tm8.py` `fsdump.py` `fslook.py` `fsprep.py` `fsproof.py` |
| `rcheck.py` | `fsprep.py` `fsproof.py` `fswrite.py` |
| `export.py` | `rexport2.py` `gnet.py` `fsgnet.py` |
| `tmfit.py` | `tm4.py` `tm10.py` |
| `tm4.py` | `tm10.py` |
| `tm10.py` | `sta.py` |
| `rexport2.py` | `tm8.py` |
| `gnet.py` | `letters.py` |
| `rtm.py` | `rtx.py` |
| `fslook.py` | `fswrite.py` |
| `fsvocab.py` | `fspark.py` |
| `celltest.py` | `mkcst3.py` |

- `gsim.cpp` `fsgsim.cpp` `rroute3.cpp` `rtime.h` `rmove.h` は文字列として読まれていないので、整形ツールにそのままかけられる。
- `fsgsim.cpp` は `gsim.cpp` とほとんど同じ内容。1本にまとめられる。