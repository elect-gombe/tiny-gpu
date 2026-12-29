# CPU プログラミングガイド (rv_pipe, Tang Nano 20K)

チップ上の RISC-V `rv_pipe` (`syn/host/mcu/rv_pipe.sv`、`MCU=2 RVP=1`) で C のプログラムを動かし、GPU を操作する方法です。GPU の命令は [gpu-guide.md](gpu-guide.md)、回路の構成と接続は [architecture.md](architecture.md) にあります。

## 1. 仕様

| 項目 | 内容 |
|---|---|
| 命令セット | rv32i + 乗算 (`rv32i_zmmul`) + 単精度の小数 (`FPU = 1`、下の「小数」)。割り算、CSR、例外はありません |
| クロック | 63 MHz |
| パイプライン | 4 段 |
| キャッシュ | 命令 4 KB とデータ 4 KB。どちらも 2 ウェイ、64 セット、1 行 32 バイト。データはライトバック |
| 命令の時間 | 普通 1 サイクル (ロード/ストアも)、成立した分岐・ジャンプ 2 |
| 追加の 1 サイクル | ロード・乗算・シフトの結果を直後の命令で使うとき。ストアの直後のロード、`sb`、`sh` |
| プログラムの場所 | `0x7F0000`〜`0x7FFFFF` の 64 KB の中だけ (プログラムカウンタは 16 ビット)。データは 8 MB のどこでも |
| 開始番地 | `0x7FFF80` (末尾 128 バイト。ローダが入る) |

### 小数 (`FPU = 1`)

小数用のレジスタ 32 本を整数とは別に持ち、乗算器は整数と兼用です。

| 項目 | 内容 |
|---|---|
| ある命令 | `FADD` `FSUB` `FMUL` `FMADD` `FMSUB` `FNMADD` `FNMSUB`、整数との変換、比較、`FSGNJ` 系、`FMV`、`FLW` `FSW` |
| ない命令 | `FDIV` `FSQRT` `FMIN` `FMAX` `FCLASS`、CSR。混ざっていると `mk.sh` が止めます |
| 速さ | 1 サイクルに 1 命令。答えを次の命令で使うと 5 サイクル待ちます (回路が自動で待ちます) |
| 丸め | 最近接・偶数。`FADD` と `FMUL` は最後のビットまで正確です |
| IEEE 754 と違う点 | `FMADD` 系は積を 32 ビットに切ってから足します (乱数の試験で約 1% が最後のビットなどで違う)。非正規化数は 0、NaN はなし、整数に入らない小数の変換結果は不定 |

```bash
FPU=1 RVP=1 OPT=-O2 MAXB=16384 syn/host/mcu/mk.sh syn/host/mcu/examples/floats.c out/floats.hex
```

- `a / b` と `sqrtf(a)` は、[`fmath.h`](../syn/host/mcu/fmath.h) を include すると掛け算の繰り返しで計算します。速さが要る所では `rsqrt(a, 2)` (1/√a) が軽いです。
- `-ffast-math` と `-ffinite-math-only` は使わないでください。コンパイラが `FMIN` / `FMAX` を出します。
- `floats.c` は計算の照合値を表示します。`python3 syn/host/mcu/rvf.py sum` と同じなら正常です。物理演算 (6 点のひも 32 本、球 4 個) は、実機で 1 秒に 644 回でした。ソフトウェアの小数では 51 回です (2026-12-29)。命令とデータが 1 つの 2 KB のキャッシュだった時は 446 回と 38 回でした。

## 2. メモリと I/O

- ビット 31 が 0: SDRAM 8 MB。番地は **バイト単位** です。GPU の番地は 32 ビット語単位なので、`CPU の番地 = 語の番地 * 4` です。
- ビット 31 が 1: I/O。語単位でだけ読み書きします。`gpu.h` の `IO[n]` は `0x80000000` からの語の配列です。

| IO[n] | 内容 |
|---|---|
| 0..31 (書く) | ラスタライザのレジスタ (`reg(r, v)`) |
| 0 (読む) | status |
| 32..39 | CTRL 0..7 (`ctrl(r, v)`) |
| 64..71 | 書き込みバッファ 8 語。71 を書くと `IO[128]` の番地へ書き出す |
| 128 | バーストの番地 (語) |
| 129, 130 | SPI フラッシュ・SD カードの選択と 32 ビット転送 |
| 138 | 8 ビットだけの転送 (上位の 8 ビットを送る。フラッシュの「書き込み許可」用。`flash_byte`)。受けた値は 130 で読む |
| 131 | その番地の 8 語をバッファへ読む |
| 132 | UART の送信 |
| 133 | LED 6 個 (ビット n が LEDn) |
| 134 | 表示するフレーム (番地 >> 16、+32 で横 640) |
| 136..143 | 読んだ 8 語 |

status のビット: 1 = busy、4 = DMA 中、5 = done、6 = 表示中のフレーム (0 番地以外)、7 = UART の受信線、8 = S2 (押すと 1)、9 = SD カードの MISO。ビット 31 は画面の 1 フィールドごとに反転します。

### LED、ボタン、SD カード

| 使うもの | `gpu.h` | メモ |
|---|---|---|
| LED 0〜5 (ピン 15〜20) | `set_leds(v)` (C++: `gpu::leds(v)`) | ビット n が 1 で LEDn が点灯。CPU のない回路 (MCU=0) では LED0 が描画完了、LED1 が PLL ロック |
| S2 (ピン 87) | `button()` (C++: `gpu::s2()`) | 押している間 0 以外。チャタリングは除いていない (1 ms ほどの間隔で読めば十分)。S1 はリセット |
| SD カード (SPI モード) | `sd_init()`、`sd_read(n, w)` (`sd.h`) | 読み出しだけ。`sd_init` は 0 で成功。`sd_read` はブロック n の 512 バイトを 128 語に読む |

SD カードはフラッシュ用のシフトレジスタを共用します。`sd_read` の呼び出しの間ならフラッシュを使えます (呼び出しの途中では使えません)。`flash_cs` はカードの選択も外します。ファイルシステムは読みません (ブロック単位です)。例: `examples/board.c` (LED を順に点灯し、S2 の回数と SD カードの内容をシリアル線に出します)。

`IO[129]` のビット: 0 = フラッシュの CS (0 で選択)、1 = SD カードを選択、初期化の低速クロック用に 2 = SD のクロック線、3 = MOSI を CPU が出す、4 = その値。

## 3. プログラムの形

```c
#include "gpu.h"
#define UN 180          /* 115200 baud: 1 ビット 6 + 3 * UN サイクル */
#define SDELAY 179
#include "uart.h"

int main(void) {
    for (;;) {
        P4("hi  "); hex(status()); nl();
        for (volatile int i = 0; i < 3000000; i++);
    }
}
```

ビルド:

```bash
RVP=1 syn/host/mcu/mk.sh main.c out/main.hex -Isyn/host/mcu
```

`out/main.hex.bin` がプログラム、`out/main.hex.elf` が逆アセンブル用です。コンパイラは ESP-IDF の `riscv32-esp-elf-gcc` です (`RVCC` で変更可)。コードは `0x7F0000` から、スタックは `0x7FFF00` から下へ伸びます。

### C で書くときの注意

- `sb` と `sh` は使えます。ただし **issue 19 の修正より前の回路では使わないでください**。書いていないバイトのビットが壊れます (安全なのは 32 ビットの `sw` だけです)。原因は GW2AR のブロック RAM のバイトイネーブルです ([syn/gw2a/bram_be](../syn/gw2a/bram_be/README.md))。今の `rv_pipe.sv` は、語を読み、混ぜて、全体を書きます。
- C ライブラリはありません。GCC が構造体のコピーや配列の初期化で `memcpy` / `memset` を呼ぶことがあります。必要なら自分で (語単位で) 書きます。
- `/` と `%` は、定数の 2 の累乗以外ではリンクエラーになります。`cubes.c` の `udiv` を使ってください。
- 文字列は使わず、`P4("abcd")` で 4 文字ずつ送ります。`put4` は 0 のバイトで止まります。
- 大きな配列は `.bss` に置かず、固定の番地を使います。`.bss` はプログラムの画像に含まれ、ローダが運ぶ量が増えます。

### C++ で書く: `gpu.hpp`

[`gpu.hpp`](../syn/host/mcu/gpu.hpp) は、GPU を使う手順をまとめたヘッダです。全部インライン関数で、標準ライブラリもコンストラクタも使いません。`mk.sh` は `.cpp` を `g++` (例外と RTTI なし) で作ります。[デモ](demos.md) はすべてこれを使っています。下は [`toon.cpp`](../syn/host/mcu/demos/toon.cpp) の書き方です。

```cpp
#include "gpu.h"
#include "gpu.hpp"
static gpu::Screen screen;                       // 画面の切り替えと GPU 待ち

gpu::upload(PS_AT, toon_ps);                     // .s から作った配列を SDRAM へ
gpu::List list{LIST};                            // 起動の列 (24 語ずつ)
list.put(0, {threads, gpu::dma(threads), {r0, r1, r2, r3}, VS_AT}, true);
list.constants(0, 0, k);                         // C[16..23]。1 は C[24..31]

screen.start();
screen.run(LIST);                                // 列を最後まで実行
screen.free_to_draw(back != 0);                  // 描く先が画面から外れるまで待つ
screen.draw({PS_AT, size, target, records, ytab, count, clear, texture, gpu::log2_size(8, 8)});
screen.idle();                                   // draw は開始するだけ
screen.present(back);                            // 30 コマ/秒までで表示
```

- `gpu::area(横のタイル数, 縦のタイル数, 行数)` はラスタの `SIZE`、`gpu::far(語)` はシェーダの `sdram()` の番地です。レジスタ番号には `gpu::RasterReg` の名前があります。
- どの待ちも画面を見ているので、表示を待つ間に CPU は次の仕事を続けられます。`-DNOWAIT` を付けると画面を待ちません (速さの測定用)。
- CPU とシェーダが同じ SDRAM の番地を使う時は、1 つのヘッダに書いて両方で読みます ([`toon_layout.h`](../shaders/toon_layout.h))。
- 今の `rvp.ld` と `crt.S` はコンストラクタを呼びません。`mk.sh` はコンストラクタのあるプログラムを断ります。
- `Screen` を使わない場合は、`gpu::run(列)`、`gpu::draw({..})` と `wait_idle()`、`gpu::free_to_draw(..)`、`gpu::show_frame(フレーム)` です。
- `examples/` の小さいプログラムは C と [`gpu.h`](../syn/host/mcu/gpu.h) のままで、レジスタを直接使います。

## 4. キャッシュと GPU の共有

GPU と CPU は同じ SDRAM を使いますが、CPU のキャッシュは GPU から見えません。

- 番地のビット 30 を立てた所へストアすると、値は書かれず、その行が SDRAM へ書き戻されて捨てられます。
- **CPU が書いたものを GPU が読む前**、**GPU が書いたものを CPU が読む前** に、この操作をします。

```c
#define MEM(w) ((volatile u32 *)((w) * 4))
static void flush(u32 word, u32 n) {        /* word から n 語を含む行を捨てる */
    for (u32 i = 0; i < n + 8; i += 8) MEM(0x10000000u | (word + i))[0] = 0;
}
```

(`0x10000000` 語 = バイト番地の `0x40000000`、つまりビット 30 です。)

命令キャッシュは気にしなくて大丈夫です。ストアで書いた命令は、`fence.i` なしで実行できます (書いた直後の 2 命令だけは古いままのことがあります)。`burst()` で書いた命令は、この仕組みを通りません。

`burst()` はキャッシュを通らず SDRAM に直接書くので、記録やシェーダを渡すのに便利です。

## 5. 読み込みと実行

回路にはシリアル線からのローダ (`bootser.S`) かフラッシュからのローダ (`boot.S`) の 32 語が入ります。

### シリアル線で送る (開発向け)

回路を SRAM に読み込むと、ローダは `00 00 02 53` を待ち、続くデータを `0x7F0000` に置いて飛びます。データは 4 バイトを 1 語とし、**上位バイトから** 送ります。コミット済みの `bootser_rvp.hex` は 4096 バイトを受け取ります。長いプログラムには `-DEND_PAGE=0x7F2` (8192 バイト) で作り直します。

ローダの差し替えに再合成は要りません。ネットリストを書き換えて、配置配線だけをやり直します。

```bash
python3 syn/host/mcu/patch_net.py NET.vg LOADER.hex OUT.vg
```

```bash
syn/host/mcu/prog.sh sram OUT.fs
```

SRAM への読み込みは、電源を切ると消えます。フラッシュの内容は変わりません。

### フラッシュから起動する (単体動作)

[standalone-20k.md](standalone-20k.md) を参照してください。

フラッシュのローダが入った回路 1 つで、PC からも送れます。フラッシュにつないだデモ (`reel.py`) が入っていれば、`reel.py take PORT` で起動し直して PC からのプログラムを待たせられます。フラッシュの変わった所だけを書く `flashwrite.py` もこれを使います ([demos.md](demos.md) の「フラッシュから起動する」)。

### 16 KB を超えるプログラム (セカンドローダー)

ローダが運ぶのはプログラムの先頭 16,384 バイトです。その後ろは、プログラム自身が `main` の前に読み込みます ([`crt.S`](../syn/host/mcu/crt.S))。回路とローダは同じままです。

```bash
RVP=1 MAXB=57344 syn/host/mcu/mk.sh main.c out/main.hex
```

- `MAXB` (プログラムの上限、バイト) を 16384 より大きくすると、`mk.sh` が読み込みの部分 (`-DSECOND`) を加えます。デモ (`demo.py`) は 57,344 です。16 KB 以下なら、何も読まずに `main` へ進みます。
- **シリアル線:** 送る側は、プログラムを最後まで続けて送るだけです (語ごとに上位バイトから)。`demo.py` の `.bin` はそうなっています。
- **flash:** `-DFLASH` を付けて作ります。flash には、プログラム (16,384 バイトより短ければ 0 で埋め、長ければそのまま)、続けてプログラムが読むデータ (`toon` のモデルなど) を並べます。ローダの語数は 4096 のままです。
- 57,344 バイトの上には、スタック (`0x7FFF00` から下) が約 8 KB 残ります。
- エミュレータ (`rvprof.c`) はプログラム全体を最初からメモリに持つので、`-DPRELOADED` を付けて作ります (`demo.py prof` はそうします)。
- 確認用: [`examples/bigprog.c`](../syn/host/mcu/examples/bigprog.c) (約 33 KB)。表の 8192 語と、後ろに置いた関数を調べて、`big 00002000 bad 00000000 far 00000000` を送り続けます。実機ではシリアル線から確かめました。flash からはエミュレータでだけ確かめています。

## 6. シリアル通信

- 115200 baud、8N1 です。CPU が 1 ビットずつ時間を数えて送受信します。
- 受信線は status のビット 7 で見ます。受信中のプログラムは、ほかのことができません。
- PC と基板の両方向に同時に流すと、基板の USB ブリッジでデータが欠けることがありました (100,000 バイト中 931)。大きなデータを返す前に、線が静かになるのを待ってください。

## 7. 例: 跳ねる立方体

より高度なデモは [demos.md](demos.md) にあります。

![跳ねる立方体](images/cubes.png)

`syn/host/mcu/cubes/` のデモは、CPU が物理、回転、投影、記録の作成を毎コマ行い、GPU が 640x480 で描きます。ホストもデータも不要です。

```bash
python3 syn/host/mcu/cubes/cubes.py build syn/build/cubes
```

```bash
python3 syn/host/mcu/patch_net.py NET.vg syn/build/cubes/bootserw.hex OUT.vg
```

(OUT.vg を配置配線して `prog.sh sram` で読み込んだあと)

```bash
python3 syn/host/mcu/cubes/cubes.py board syn/build/cubes /dev/cu.usbserial-XXXX
```

`board` はプログラムを送り、画面の 1 コマを受け取って、PC で同じコマを描いたモデルと全画素を比べます。実機では 30.00 fps (上限) で、比べたコマは 307,200 画素すべてが一致しました。
