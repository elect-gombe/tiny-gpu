# ブランチの地図

2027-01-01 時点。どのブランチに最新のものがあるかをまとめたものです。

```mermaid
flowchart LR
  master["master<br/>元の tiny-gpu"] --> feat["feat/* と lut-reduce<br/>(PR 1〜9)"] --> speed["speed<br/>(PR 10)"]
  speed -.-> tc["tang-console-138k<br/>(PR 18)"] --> common["common<br/>20K と 138K の共通ソース"]
  common --> fast["138k-fast80<br/>138K の回路、最新"]
  common --> linux["linux-ae350-mem<br/>Linux、ドライバ、Mesa"]
  common --> s20["spirv-20k<br/>20K の最新"]
  fast --> arch["arch-docs<br/>この説明と図"]
  exp["138k-sim-experiments"] --> arch
  sdd["docs-sd-dma"] --> arch
  master --> p16["place-16t"] --> pg["place-16t-gpu<br/>(PR 16)"] --> pt["place-toolkits<br/>(PR 17)"] --> web["web-placer<br/>配置ツールの最新"]
  speed -.-> sc["shader-compiler"] --> s32["shc32"] --> vs["vulkan-shader<br/>シェーダコンパイラ"]
```

点線は、途中から分かれたことを表します (分かれた元の先頭までは含みません)。

## 今使うもの

| ブランチ | 内容 |
|---|---|
| `138k-fast80` | 138K の回路。作業中 |
| `linux-ae350-mem` | 138K の Linux、ドライバ、起動プログラム、デスクトップ。回路のソースは古い版なので、回路は `138k-fast80` を使う |
| `web-placer` | 配置ツール。作業中。`place-toolkits` を全部含む |
| `spirv-20k` | 20K の最新 (`common` + 3 コミット) |
| `vulkan-shader` | シェーダコンパイラ (`shc32` を全部含む) |
| `arch-docs` | `138k-fast80`、`docs-sd-dma`、`138k-sim-experiments` を合わせ、構成図とこの地図を足したもの |

## まだ合わせていないもの

| 組み合わせ | 状態 |
|---|---|
| `linux-ae350-mem` → `138k-fast80` | 回路のファイルなど 10 個以上で衝突する。`driver/` は衝突しない。回路は `138k-fast80` を正とするのがよい |
| `spirv-20k` → `138k-fast80` | `src/core_pipe_wide.sv` の 1 個で衝突する |
| `web-placer` → `138k-fast80` | `syn/gw2a/place` が両方で別々に足されていて衝突する |
| `speed` → `138k-fast80` | 1 コミット (20K の実機で見つかった 3 つの不具合) がコミットとしては入っていない。`common` の統合の時に中身が入ったかは、ここでは調べていない |
| `vulkan-shader-pixels` → `vulkan-shader` | 2 コミットが別 |

## ほかのブランチに全部入っているもの

消しても、コミットは右のブランチに残ります。

| ブランチ | 含むブランチ | 開いている PR |
|---|---|---|
| `shc-select`、`shc-order` | `shader-compiler` | なし (14、15 は取り込み済み) |
| `shader-compiler`、`shc32` | `vulkan-shader` | なし |
| `common` | `138k-fast80` | なし |
| `docs-sd-dma`、`138k-sim-experiments` | `arch-docs` | なし |
| `fix-138k-raster-ddr` | `138k-fast80` (同じ変更が別のコミットで入っている) | なし |
| `tang-console-138k` | `common` | 18 |
| `feat/warps`、`feat/pipeline`、`feat/icache`、`feat/wide-regs`、`feat/fp`、`feat/raster`、`feat/perf`、`feat/perf2`、`feat/sdram`、`lut-reduce` | `138k-fast80` | 1〜9 |
| `place-16t`、`place-16t-gpu`、`place-toolkits` | `web-placer` | 16、17 |

PR の元や先になっているブランチは、消すと PR が閉じるので、PR を片付けるまで残します。
`feat/sdram-shading` と `wip/core-binning` は、どこにも入っていない古い試作 (2026-12-20) です。
