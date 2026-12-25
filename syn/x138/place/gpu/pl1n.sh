# pl1.sh NAME (Ubuntu): w3d/NAME.pl -> slots -> w3d/NAME.db ; the constraint file for Gowin beside it
S=$(cd "$(dirname "$(readlink -f "$0")")" && pwd); cd ~/place16t/w3; mkdir -p sl; paste -d' ' <(grep '^c' data/nr | cut -d' ' -f2) <(tr -d '\r' < $S/w3d/$1.pl | cut -d' ' -f2,3) > sl/$1.pl
python3 py/slotcst.py sl/$1.pl sl/$1.cst > sl/$1.txt || { tail -3 sl/$1.txt; exit 1; }; grep -E 'moved|checks|cells with|do not fit' sl/$1.txt | cut -c1-330
cp sl/$1.cst sl/$1.cst.slots sl/$1.cst.pl $S/w3d/; python3 $S/mkdb.py sl/$1.cst.pl sl/$1.cst.slots $S/w3d/f4.pos $S/w3d/$1.db
