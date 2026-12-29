# 構成と接続 (Tang Nano 20K, I32 版)

対象は、基板が単体で動くときの回路です。パラメータは `I32=1 RF2X=2 TILE=1 MCU=2 RVP=1 FB_W=640 FB_H=480` と、`syn/gowin/run.sh` の既定値 (4 ワープ、FP 4 レーン) です。
命令とプログラムの書き方は [gpu-guide.md](gpu-guide.md)、[cpu-guide.md](cpu-guide.md) にあります。

## 1. チップ全体

![回路全体](images/chip.svg)

下は同じ内容の詳しい版です。

```mermaid
flowchart LR
  subgraph top["fpga_band_host"]
    PLL["rPLL / CLKDIV"]
    subgraph sys["band_host_system"]
      CPU["rv_pipe (RISC-V)"]
      HOST["spi_host\n(レジスタ、ホストポート)"]
      GPU["gpu"]
      DMEM["dmem_sd\n(データキャッシュ、共有/頂点メモリ)"]
      SCAN["fb_scan"]
      ARB["sd_arb (7 クライアント)"]
      SDC["sdram_ctrl"]
    end
    VID["video_dvi + OSER10"]
  end
  SDRAM[("SDRAM 8 MB\n32 ビット")]
  FLASH[("SPI フラッシュ")]
  UART["USB シリアル"]
  HDMI["HDMI"]
  SPI["外部の SPI ホスト (任意)"]

  CPU -- "I/O ストア: x_we, x_a[7:0], x_d[31:0]" --> HOST
  SPI --> HOST
  HOST -- "reg_we, reg_addr[4:0], reg_wdata[31:0]" --> GPU
  HOST -- "ctl_reset, ctl_start, pbase, dbase0..3" --> GPU
  HOST --- FLASH
  CPU --- UART
  CPU -- "行の読み書き" --> ARB
  GPU -- "データ 4 チャネル\nアドレス 23b, データ 16b+16b" --> DMEM
  GPU -- "gfx_* (テクスチャ、記録、フレーム)" --> ARB
  GPU -- "命令の読み込み (64b)" --> ARB
  DMEM -- "行の読み書き、DMA" --> ARB
  DMEM -- "vm_* (頂点メモリ = テクスチャ RAM)" --> GPU
  HOST -- "8 語バッファ" --> ARB
  SCAN --> ARB
  ARB -- "req, we, addr[20:0], nb, 32b" --> SDC --> SDRAM
  SCAN -- "fb_d[15:0]" --> VID --> HDMI
  VID -- "fb_x, fb_y, row_start, frame_start" --> SCAN
```

### クロック

| クロック | 周波数 | 使う所 |
|---|---|---|
| 入力 | 27 MHz | rPLL の元 |
| `clk_ser` | 126 MHz | TMDS の直列化と表、GPU のレジスタファイルと定数メモリ (`clk2`) |
| `clk_gpu` | 63 MHz | GPU、CPU、SDRAM コントローラ、その他すべて |
| `clk_pix` | 25.2 MHz | 映像 (640x480 @ 60 Hz) |
| SDRAM のクロック | 63 MHz | 126 MHz の位相をずらした出力 (`CLKOUTP`) で作り、`clk_gpu` より約 2.5 ns 遅らせる |

### SDRAM の調停 (`sd_arb`、番号が小さいほど優先)

| 番号 | クライアント | 1 回の量 |
|---|---|---|
| 0 | `fb_scan` (画面の読み出し) | 8 語 x nb |
| 1 | CPU のキャッシュ行 | 8 語 |
| 2 | GPU の描画 (`gfx_*`。中でさらに 3 クライアントを調停) | 8 語 x nb |
| 3 | ホストの 8 語バッファ (SPI / CPU の burst) | 8 語 |
| 4 | データキャッシュ (`dmem_sd`) | 8 語 |
| 5 | 命令キャッシュの充填、起動記述子の読み込み | 16 語 / 8 語 |
| 6 | 共有メモリの DMA (`dmem_sd`) | 8 語 x nb |

GPU の中の 3 クライアント (`raster.sv` の `sarb`): 0 テクスチャキャッシュ、1 `band_ctl` (記録、y テーブル、フレーム書き出し)、2 テクスチャの書き込み。

## 2. GPU

### 2.1 ブロック図

![GPU コア](images/core.svg)

```mermaid
flowchart TB
  DCR["dcr (スレッド数)"] --> DISP["dispatch"]
  DISP -- "start/reset, block_id, thread_count\n(ワープごと)" --> CORE
  RAST["raster\n(タイル描画、ROP)"] -- "preload: レジスタの初期値\nwarp start / reset PC" --> CORE

  subgraph CORE["core_pipe_wide (1 コア、4 ワープ x 4 スレッド)"]
    IC["命令キャッシュ\n512 行 x 64b"] --> IB["命令バッファ (ワープごと 2 個)\npdec"]
    IB --> ISS["ISSUE\nスコアボード (待ちフィールド)"]
    ISS --> RF["レジスタファイル rf_u2x x4 レーン\nR と F、clk2 で 2R2W"]
    RF --> EX["EXEC"]
    EX --> ALU["整数 ALU x4\n(加減算、論理、比較、乗算/シフト)"]
    EX --> DV["分岐と合流\nam マスク、スタック 16 段"]
    EX --> FPU["fp_exec\nFP 4 レーン + FRCP 1"]
    EX --> LSU["LSU x4 (全ワープで共有)"]
    ALU --> WB["WB"]
    FPU --> RF
    LSU --> RF
    WB --> RF
  end

  IC <-- "program_mem: PC[9:0] / 64b" --> SDR["SDRAM (sd_arb)"]
  LSU <-- "data_mem 4 チャネル\nvalid/ready, addr[22:0], data[15:0]+hi" --> DMEM["dmem_sd"]
  EX -- "tq_*: TEX (4 レーンの u, v, rd)" --> RAST
  RAST -- "tr_*: テクセル" --> RF
  EX -- "emit_*: 色 4、深さ 4" --> RAST
  EX -- "c_raddr[8:0]" --> RAST
  RAST -- "c_q[31:0]: 定数 C[]" --> FPU
```

### 2.2 パイプライン

| 段 | すること |
|---|---|
| ISSUE | 命令がそろい、待ちが解けたワープを順番に 1 つ選ぶ |
| READ | レジスタを読む (`clk2` の中間の縁で、アドレスはレジスタから) |
| EXEC | 整数演算、分岐の判定。メモリ、FP、TEX はここで各ユニットへ渡す |
| WB | 整数の結果を書く。FP、ロード、TEX は終わった時に書き込みポートを使う |

- 発行は 1 サイクルに 1 命令 (1 ワープの 4 スレッド分) です。
- 依存の待ちは、命令の中の「待ちフィールド」で指定します (`SB=2`、`sim/sbann.py` が付ける)。回路はレジスタ番号を比べません。
- スレッドが分かれたときは、有効マスク `am` と、(合流点、戻り先、スレッド) のスタックで扱います。

### 2.3 ユニット

| ユニット | 数 | 内容 |
|---|---|---|
| 整数 ALU | 4 レーン | 32 ビットの加減算 (キャリーチェーン)、論理、比較 |
| 整数乗算 | 4 (36x36 DSP) | `MUL` `MULHU` `SHL` `SHR` |
| FP (`fp_exec`) | 4 レーン | FADD/FSUB/FMUL/FMA、比較、変換。仮数 18 ビット |
| 逆数 (`frcp`) | 1 (4 レーンで共有) | 表 (TMDS の表と同じ BSRAM の中) + ニュートン法 1 回 |
| LSU | 4 | 4 ワープで共有。偶数番地の 32 ビットは 1 回で運ぶ |
| レジスタ | 4 ワープ x 4 レーン | R0..R28、F0..F31。レーンごとに BSRAM 2 個 (`rf_u2x`) |
| 分岐スタック | 4 ワープ x 16 段 | BSRAM 1 個 |

### 2.4 ラスタライザ (`raster`)

```mermaid
flowchart LR
  REG["ホストレジスタ\n0..31"] --> CTL
  CTL["band_ctl\ny テーブルと記録の読み込み\nエッジの初期値\nフレーム書き出し"] --> SCANR["スキャナ\n2x2 クアッド、早期深度"]
  CTL --> CMEM["定数メモリ (1 サイクルに 2 回読む)"]
  SCANR --> Q["クアッドの待ち行列"]
  Q --> LAUNCH["起動\nR1, R2, F0, F1 を preload"]
  LAUNCH --> CORE["core のワープ"]
  CORE -- "EMIT" --> ROP["ROP: Z テスト"]
  ROP --> BUF["色 / Z バッファ\n64x64 タイル、4 バンク (2x2)"]
  CORE -- "TEX" --> TC["tex_cache\n4x4 テクセルの行"]
  BUF --> CTL
  CTL <--> SD["SDRAM"]
  TC <--> SD
```

- 画面は 64x64 のタイルに分けて描きます (`TILE=1`)。色バッファは 2 面で、描いている間にもう 1 面を書き出します。Z バッファは 1 面です。
- Z の消去: Z の語は 18 ビットで、上の 2 ビットが世代番号です。今と違う世代の語は「消去済み」(`16'hFFFF`) として読みます。タイルの消去は世代を 1 つ進めるだけで、4 回に 1 回だけバッファを書きます。
- `tex_cache` のデータ RAM は、compute の起動中は `dmem_sd` の頂点メモリになります (`vm_*`)。

### 2.5 データメモリ (`dmem_sd`)

```mermaid
flowchart LR
  LSU["LSU 4 チャネル"] --> PICK["1 チャネルを選ぶ\n(PAR=2: 条件が合えば 2 つ)"]
  PICK --> CACHE["データキャッシュ\n8 KB、32B/行、ダイレクト、ライトバック"]
  PICK --> SM["共有メモリ 4K 語\n2 バンク (領域 2)"]
  PICK --> VM["頂点メモリ 4K 半語\n(テクスチャ RAM を借用)"]
  CACHE <--> SD["SDRAM"]
  DMA["DMA"] <--> SM
  DMA <--> SD
```

番地 (16 ビット単位、23 ビット) の意味は次のとおりです。

| 番地 | 行き先 |
|---|---|
| ビット 22 = 1 | SDRAM の 8 MB 全体 |
| `A[17:16]` = 0 | `base0`。`A[15]` = 1 の上半分は `base1` |
| `A[17:14]` = 2 (`0x8000` 台) | 頂点メモリ |
| `A[17:16]` = 1, 3 | `base1`, `base3` の 64K 半語の窓 |
| `A[17:16]` = 2 | 共有メモリ (`base2`、DMA 付き) |

起動の終わりに、汚れた行を書き戻してから DONE を立てます。詳しい規則は `syn/host/dmem_sd.sv` の先頭にあります。

## 3. CPU (`rv_pipe`)

```mermaid
flowchart LR
  F["F\n命令の番地を出す"] --> D["D\n命令、レジスタ読み、バイパス"]
  D --> X["X\n加算/比較/分岐先"]
  X --> M["M\nロード、乗算、書き戻し"]
  M --> RF["rf1 / rf2 (LUT RAM)"]
  X -- "小数の計算" --> F14["F1〜F4\n大小比較、桁合わせと加算、正規化、丸め"]
  F14 --> FF["ff1 / ff2 / ff3\n小数レジスタ (LUT RAM)"]
  M -- "FLW、FMV" --> FF
  FF -- "書き込み待ちなら D で待つ" --> D
  RF --> D
  F -- "番地" --> IC["命令キャッシュ 4 KB (c0, c1)\n2 ウェイ、64 セット x 32B\nタグは LUT RAM"]
  IC --> D
  X -- "番地" --> DC["データキャッシュ 4 KB (d0, d1)\n2 ウェイ、64 セット x 32B\nタグは LUT RAM"]
  DC --> M
  DC <-- "8 語の読み込み / 書き戻し\nm_req, m_we, m_addr[20:0]" --> ARB["sd_arb"]
  ARB -- "8 語の読み込み" --> IC
  M -- "bit31=1: io_we, io_re, io_a[9:0], io_d\nio_ready で待つ" --> IO["レジスタ、UART、フラッシュ"]
  MUL["乗算器 36x36\n(シフトも使う)"] --- M
  X --- MUL
```

- キャッシュは命令用とデータ用に分かれているので、ロード/ストアも 1 サイクルです。1 ウェイが SDPX9B 1 個で、両方のウェイを同時に読みます。入れ替えるウェイは 1 ビット (`rot`) で交互に決めます。
- 命令は 64 KB の範囲に限られます。そのため命令のタグは 1 ウェイ 5 ビットと有効ビットだけです (`ct0`、`ct1`、LUT RAM)。
- 命令のタグを BSRAM の余りの 4 ビットに置く形も試しましたが、やめました。LUT は約 50 個減りますが、BSRAM の出力は 2.3 ns 遅く、一致の判定、ウェイの選択、命令の解読が全部その後ろに並んで、回路で一番遅い経路になりました。
- ストアした命令がそのまま動くように、2 つの決まりがあります。データの行に初めて書く時は、同じセットの命令の行を無効にします (`kill`)。命令の行を読み込む前には、データキャッシュを調べ、書き換えた行があれば先に SDRAM へ戻します (`S_LOOK`、`S_CHK`)。
- `sb` / `sh` は、語を読んで混ぜ、32 ビット全体を書きます。GW2AR のブロック RAM はバイトイネーブルが正しく動かないためです ([syn/gw2a/bram_be](../syn/gw2a/bram_be/README.md))。
- ローダ 32 語は両方のキャッシュのウェイ 0 の最後の 4 行に初期値として入り、データ側から追い出される時に SDRAM へ書かれます。
- 起動: ローダがプログラムを `0x7F0000` に置いて飛びます。CTRL などの I/O は [cpu-guide.md](cpu-guide.md) の表を参照してください。

## 4. 資源

Gowin EDA (Standard 版) の合成結果です (2026-12-27、issue 20 の修正後)。

| モジュール | LUT | ALU | FF | BSRAM | DSP |
|---|---|---|---|---|---|
| 全体 | 12,851 | 2,057 | 7,855 | 46 / 46 | 36x36: 5、18x18: 13 ほか |
| `gpu` | 9,387 | 1,658 | 6,589 | 31 | 36x36: 4、18x18: 13 |
| ├ コア | 6,867 | 707 | 4,372 | 11 | |
| │ └ `fp_exec` | 2,587 | 373 | 1,762 | 0 | 18x18: 13 |
| └ `raster` | 2,444 | 933 | 2,141 | 20 | |
| 　 ├ `band_ctl` | 1,128 | 374 | 743 | 1 | |
| 　 └ `tex_cache` | 362 | 37 | 183 | 4 | |
| `dmem_sd` | 1,291 | 252 | 285 | 9 | |
| `rv_pipe` | 1,106 | 117 | 316 | 1 | 36x36: 1 |
| `sdram_ctrl` | 324 | 0 | 156 | 0 | |
| `spi_host` | 275 | 0 | 266 | 0 | |
| `sd_arb` | 214 | 0 | 9 | 0 | |
| `fb_scan` | 89 | 12 | 55 | 1 | |
| `video_dvi` | 84 | 18 | 49 | 1 | |

モジュールの値は、下の階層を含みます。LUT、ALU、FF は上の日付のもので、BSRAM の列だけは issue 23 の後の値です。

issue 22、23 の後の回路は、配線後で BSRAM 41 / 46 (前は 46)、Logic 16,216 / 20,736 (79%、前は 16,004)、RAM16 156 (前は 124)、レジスタ 8,180 (前は 7,929) です (2026-12-29)。空けたのは次の 5 個です。 その後、フラッシュへの 8 ビット転送 (`IO[138]`) を足した回路は Logic 16,280 (+64)、レジスタと BSRAM は同じ、`clk_gpu` は 72.9 MHz です (2026-12-29)。 CPU に小数の命令 (`FPU = 1`) を足した回路は Logic 17,696 (86%)、うち CPU は LUT 2,022 (前 1,105)、ALU 344 (前 117)、RAM16 116 (前 68)、レジスタ 589 (前 316) です。BSRAM と DSP は同じで、違反は 0、`clk_gpu` は 70.7 MHz です。 CPU のキャッシュを命令 4 KB とデータ 4 KB (2 ウェイ) に分け、遅い経路を直した回路は Logic 17,976 (87%)、BSRAM 44、レジスタ 8,468、DSP 19.5 / 24、うち CPU は LUT 2,123 です。使う配置 (`r_s2r3`) は、`clk_gpu` の中の経路なら 1.2 ns の余裕を引いても違反 0 です。定数の読み出し (`cap_*` から `s3_val`、半サイクル) の 4 か所は、その余裕に最大 0.70 ns 足りません (63 MHz 自体には 0.50 ns 余ります)。同じネットリストの別の配置 (`r_s1r3`) はこの経路が 63 MHz に 0.67 ns 足りず、実機で `mandel` が全コマ間違いました。`report20.py` は、余裕を除いても足りない配置に `DO NOT USE` と書きます。 `r_s2r3` は実機で 9 つのデモを確かめました。6 つは良品の回路と 390 コマの照合値が全部一致し、`model`、`toon`、`dragon` は 1 コマずつ PC のモデルとの違いが 0 画素でした (2026-12-29、基板 1 枚、SRAM への読み込み)。

- テクスチャのタグ (2 個): LUT RAM に置きました。
- 定数の写し (1 個): `FMAC` は C[k] と C[k-1] を使います。1 個の BSRAM を 126 MHz で 2 回読みます (`rf_u2x.sv` の `cmem_2r`)。C[k] は前の半サイクルだけ出ているので、中間の縁のレジスタ (`cap_mid`) で受けてから掛けます。C[k-1] は後の半サイクルに出て、加数のレジスタに入ります。命令のサイクル数は変わりません。`cap_mid` は中間の縁でだけ値を取ります。共有の縁でも取り直す作りにすると、`clk_gpu` のレジスタが値を取る瞬間に入力が変わります。2 つのクロックは別の配線で届きますが、タイミング解析はそのずれを 0 とみなすので、違反 0 と出る配置でも `julia` と `mandel` の絵が壊れました。
- TMDS の表 (1 個) と `frcp` の表 (1 個): 3 色と逆数の表が 1 個の BSRAM に入っています (`tmds_tab.sv` の `tmds_tab3`)。ポート A は 1 画素 (5 サイクル) の間に青と緑を読みます。ポート B は `clk_gpu` の中間の縁で逆数を、残りの縁で赤を読みます。逆数の番号はレジスタに 1 サイクル早く出ているので、逆数の命令も遅くなりません。

BSRAM 44 個の内訳は次のとおりです。

| 使う所 | 個 |
|---|---|
| レジスタファイル (4 レーン x 2) | 8 |
| 命令キャッシュ、分岐スタック | 3 |
| 色バッファ (4 バンク x 2 面)、Z (4)、定数 (1) | 13 |
| `tex_cache` (タグは LUT RAM) | 4 |
| `band_ctl` | 1 |
| データキャッシュ (4)、共有メモリ (4)、タグ (1) | 9 |
| CPU のキャッシュ (命令 2、データ 2) | 4 |
| 画面の行バッファ | 1 |
| TMDS (3 色) と逆数の表 | 1 |

## 5. ソースの対応

| 部分 | ファイル |
|---|---|
| ボードの最上位 | `syn/host/fpga_band_host.sv` |
| システムの結線 | `syn/host/band_host_system.sv` |
| CPU | `syn/host/mcu/rv_pipe.sv` |
| ホストポート | `syn/host/spi_host.sv` |
| データメモリ | `syn/host/dmem_sd.sv` |
| GPU の最上位 | `src/gpu.sv`、`src/dispatch.sv`、`src/dcr.sv` |
| コア | `src/core_pipe_wide.sv`、`src/fp_exec.sv`、`src/fpu32r.sv`、`src/frcp*.sv`、`src/rf_u2x.sv`、`src/lsu.sv` |
| 描画 | `src/raster.sv`、`src/band_ctl.sv`、`src/tex_cache.sv` |
| SDRAM、映像 | `src/sd_arb.sv`、`src/sdram_ctrl.sv`、`src/fb_scan.sv`、`src/video_dvi.sv` |

`src/` には、このビルドで使わないファイル (`core.sv`、`core_pipe.sv`、`alu.sv`、ほかのレジスタファイルなど) もあります。
