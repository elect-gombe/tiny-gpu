# fsvoc.sh (Ubuntu-24.04): every setting that Gowin's files show -> ~/oss/fs/voc.pickle
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
date +%T
python3 bitstream/fsvocab.py build $F/voc.pickle gw/*/prj/impl/pnr/*.fs 2>&1 | tail -5 | cut -c1-600
date +%T
ls -la $F/voc.pickle
