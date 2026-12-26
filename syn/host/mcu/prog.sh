#!/bin/sh
# prog.sh sram X.fs: the circuit into the chip (gone without power); prog.sh data X.bin: a flash image (image.py) to byte 0x100000 of the board's flash. Tang Nano 20K, Gowin's programmer
P=${PROGRAMMER:-/Applications/GowinIDE.app/Contents/Resources/Gowin_EDA/Programmer}; F=$(cd "$(dirname "$2")" && pwd)/$(basename "$2"); cd "$P/bin" || exit 1; export DYLD_FRAMEWORK_PATH=$P/lib DYLD_LIBRARY_PATH=$P/lib
C="--device GW2AR-18C --cable-index 4 --channel 0"
case $1 in
sram) ./programmer_cli $C --frequency 15MHz --run 2 --fsFile "$F";;
data) echo "switched off: programmer_cli --run 32 ignored --spiaddr and wrote to byte 0, over the board's own circuit"; exit 1;;
*) echo "prog.sh sram|data FILE"; exit 1;;
esac
