#!/bin/sh
# runanim.sh NET.fs PORT DIR COUNT OUT [SECONDS] [-DONEFRAME ..]: COUNT frames of DIR (run_spvf.py's m000 ..) made into an image (anim.py), the circuit into the board's volatile memory, the image over the serial line, then what the board tells
set -e
H=$(cd "$(dirname "$0")" && pwd); G=$1; P=$2; D=$3; N=$4; O=$5; S=${6:-5}; shift 5; [ $# = 0 ] || shift; mkdir -p "$O"
python3 "$H/anim.py" "$D" "$N" "$O/frame"; "$H/mk.sh" "$H/anim.c" "$O/an.hex" -I"$O" "$@" > /dev/null; "$H/mk.sh" "$H/load.c" "$O/lo.hex" > /dev/null; "$H/mk.sh" "$H/load.c" "$O/lo_ser.hex" -DSERIAL > /dev/null
python3 "$H/anim.py" "$D" "$N" "$O/flash" "$O/lo" "$O/an"; "$H/prog.sh" sram "$G" 2>&1 | grep -iE "error|Finished"; SEND="$O/flash.ser" python3 "$H/watch.py" "$P" "$S" | cut -c1-80
