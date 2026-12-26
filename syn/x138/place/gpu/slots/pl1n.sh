# pl1n.sh NAME (Ubuntu): w3d/NAME.pl -> slots -> w3d/NAME.cst, the constraint file for Gowin; with
# w3d/f4.pos (slots/basepos.py) also w3d/NAME.db, which our own routing starts from
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
mkdir -p sl
paste -d' ' <(grep '^c' work16/nr | cut -d' ' -f2) \
  <(tr -d '\r' < "$S/w3d/$1.pl" | cut -d' ' -f2,3) > sl/$1.pl
if ! python3 "$S/slots/slotcst.py" sl/$1.pl sl/$1.cst > sl/$1.txt; then
  tail -3 sl/$1.txt
  exit 1
fi
grep -E 'moved|checks|cells with|do not fit' sl/$1.txt | cut -c1-330
cp sl/$1.cst sl/$1.cst.slots sl/$1.cst.pl "$S/w3d/"
[ ! -f w3d/f4.pos ] || python3 "$S/slots/mkdb.py" sl/$1.cst.pl sl/$1.cst.slots "$S/w3d/f4.pos" "$S/w3d/$1.db"
