"""draw.py NAMES PLACEMENT OUT.png TITLE : a picture of a placement, coloured by function. PLACEMENT: a .pl ("kind y x" a cell) or export.py's netlist file n
(its "c kind y x" lines). Row 0 at the top (Gowin's R0). A tile's colour: the function with the most cells there, paler where the tile is emptier."""
import sys, re, collections
from PIL import Image, ImageDraw, ImageFont
names = [l.split(' ', 1) for l in open(sys.argv[1]).read().split('\n') if l]
L = open(sys.argv[2]).read().split('\n')
pl = [tuple(map(int, l.split()[1:4])) for l in L if l.startswith('c ')] if L[0].startswith('c ') else [tuple(map(int, l.split()[:3])) for l in L if l]
assert len(pl) == len(names), (len(pl), len(names))
CAT = [('浮動小数点演算 (FPU)', (230, 80, 60), r'fpu\.'), ('レジスタファイル', (245, 160, 40), r'/frf\.'),
       ('整数演算・命令制御 (コア)', (240, 210, 60), r'core_instance'), ('テクスチャ', (170, 90, 200), r'/tc(\[\d+\])?\.on'),
       ('ラスタライザ・タイル', (60, 170, 80), r'raster'), ('共有メモリ・キャッシュ', (50, 120, 220), r'sys/dmem'),
       ('DDR3 ポート', (60, 190, 210), r'^ports'), ('CPU への橋渡し', (240, 60, 170), r'mc\.chip\.cpu'),
       ('ホスト・画面出力', (140, 110, 80), r'sys/host|sys/scan|^vid|^hd|^rv|obuf|ibuf'), ('その他', (130, 130, 130), r'.')]
cat = [next(i for i, (_, _, p) in enumerate(CAT) if re.search(p, n)) for _, n in names]
W, H, sx, sy = 182, 110, 8, 9; ox, oy = 40, 70
im = Image.new('RGB', (ox + W * sx + 400, oy + H * sy + 60), 'white'); d = ImageDraw.Draw(im)
F = lambda s: ImageFont.truetype('/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc', s)
box = lambda x, y, w=1, h=1: (ox + x * sx, oy + y * sy, ox + (x + w) * sx - 1, oy + (y + h) * sy - 1)
d.text((ox, 12), sys.argv[4], font=F(24), fill='black')
d.rectangle(box(0, 0, W, H), fill=(248, 248, 248), outline='black')
d.rectangle(box(0, 0, 14, H), fill=(214, 232, 240))                             # the columns kept for the DDR3 controller
for k in range(6):
    for y, c in ((10 + 18 * k, (222, 222, 236)), (19 + 18 * k, (236, 228, 218))):
        if y < H: d.rectangle(box(0, y, W, 1), fill=c)                            # block RAM rows, multiplier rows
tile = collections.defaultdict(collections.Counter); hard = []
for (ty, name), c, (k, y, x) in zip(names, cat, pl):
    if ty in ('AE350_SOC', 'IP', 'OSER10', 'PLL'): hard.append((ty, name, y, x)); continue
    if ty in ('DPB', 'SDPB', 'SDPX9B') or ty.startswith('MULT'): hard.append((ty, name, y, x, c)); continue
    if ty.endswith('BUF'): continue
    tile[x, y][c] += 1
for (x, y), n in tile.items():
    c = n.most_common(1)[0][0]; a = min(1.0, .3 + sum(n.values()) / 12)
    d.rectangle(box(x, y), fill=tuple(int(255 - (255 - v) * a) for v in CAT[c][1]))
for h in hard:
    if len(h) == 5:
        ty, name, y, x, c = h; r = box(x - 1, y, 3, 1); r = (r[0], r[1] - 2, r[2], r[3] + 2)
        if ty.startswith('MULT'): d.ellipse((r[0] + 5, r[1], r[2] - 5, r[3]), fill=CAT[c][1], outline='black')
        else: d.rectangle(r, fill=CAT[c][1], outline='black', width=2)
def mark(x, y, w, h, text, col, tx, ty):
    d.rectangle(box(x, y, w, h), fill=col, outline='black', width=3); d.text((ox + tx * sx, oy + ty * sy), text, font=F(15), fill='black', stroke_width=3, stroke_fill='white')
for h in hard:
    if h[0] == 'AE350_SOC': mark(152, 0, 18, 4, 'AE350 (ハード RISC-V)', (240, 60, 170), 140, 5)
os_ = [h for h in hard if h[0] == 'OSER10']
if os_:
    for h in os_: mark(W - 3, min(h[2], H - 3), 3, 2, '', (40, 40, 40), 0, 0)
    d.text((ox + 160 * sx, oy + 97 * sy), 'HDMI 出力', font=F(15), fill='black', stroke_width=3, stroke_fill='white')
d.text((ox + 1 * sx, oy + 50 * sy), 'DDR3\nコント\nローラ\n用の列', font=F(15), fill='black', stroke_width=3, stroke_fill=(214, 232, 240))
lx, ly = ox + W * sx + 20, oy; tot = collections.Counter(cat)
ram = collections.Counter(c for (t, _), c in zip(names, cat) if t in ('DPB', 'SDPB', 'SDPX9B')); mul = collections.Counter(c for (t, _), c in zip(names, cat) if t.startswith('MULT'))
for i, (label, col, _) in enumerate(CAT):
    d.rectangle((lx, ly, lx + 22, ly + 22), fill=col, outline='black'); d.text((lx + 32, ly), label, font=F(17), fill='black')
    d.text((lx + 32, ly + 23), 'セル %s / BSRAM %d / 乗算器 %d' % (format(tot[i], ','), ram[i], mul[i]), font=F(13), fill=(80, 80, 80)); ly += 52
ly += 16
d.rectangle((lx, ly, lx + 30, ly + 14), fill=(130, 130, 130), outline='black', width=2); d.text((lx + 40, ly - 3), 'BSRAM (四角)', font=F(15), fill='black'); ly += 28
d.ellipse((lx + 5, ly, lx + 25, ly + 16), fill=(130, 130, 130), outline='black'); d.text((lx + 40, ly - 3), '乗算器 DSP (丸)', font=F(15), fill='black'); ly += 28
d.rectangle((lx, ly, lx + 30, ly + 9), fill=(222, 222, 236)); d.text((lx + 40, ly - 6), 'BSRAM の行', font=F(15), fill='black'); ly += 26
d.rectangle((lx, ly, lx + 30, ly + 9), fill=(236, 228, 218)); d.text((lx + 40, ly - 6), 'DSP の行', font=F(15), fill='black')
d.text((ox, oy + H * sy + 12), '行 0 が上 (Gowin の R0)。マスの色はそのマスで一番多い機能、薄いほど空き。DDR3 コントローラ内部のセルは表示していない。', font=F(14), fill=(80, 80, 80))
im.save(sys.argv[3]); print(im.size, len(hard))
