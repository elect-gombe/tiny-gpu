# basepos.py DESIGN.pickle OUT : kind and place (row, column, slot) of every cell, 0 0 0 without a
# place
import pickle, sys

D = pickle.load(open(sys.argv[1], 'rb'))
with open(sys.argv[2], 'w') as f:
    for c, p in zip(D['cells'], D['pos']):
        f.write('%d %d %d %d\n' % (c[0], *(p[:3] if p else (0, 0, 0))))
