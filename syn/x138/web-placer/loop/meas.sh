# meas.sh RUN DATA PLACE : Gowin's real wires of a finished run -> meas/RUN (routes.bin, hot.json, what.txt)
cd "$(dirname "$0")"; R=/c/fpga/runtime; A=/c/fpga/gpu-place; export PYTHONIOENCODING=utf-8
$R/python/python.exe meas.py $A/data/$2 $3 meas/$1 && $R/python/python.exe -X utf8 $A/tools/routes.py meas/$1 gw/$1/prj/impl/pnr/net.fs meas/$1/routes.bin $1 > meas/$1/routes.log 2>&1; tail -3 meas/$1/routes.log | cut -c1-300; $R/node/bin/node.exe meas.mjs meas/$1 | tee meas/$1/what.txt
