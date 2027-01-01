#!/bin/sh
# clock.sh HZ IN.dtb OUT.dtb: the same device tree for a circuit with another clock: the CPU's timer, the UART and the SD card's sender hang on it. DTC: the program dtc
d=${DTC:-dtc}; set -e; [ -s "$2" ] && [ "$1" -gt 0 ]
$d -q -I dtb -O dts "$2" | awk -v hz="$1" '/timebase-frequency/ || (/clock-frequency/ && u) { sub(/<.*>/, "<" hz ">"); n++ } /serial@/ { u = 1 } /}/ { u = 0 }
	{ print } /tinygpu,console138k-sd/ { print "clock-frequency = <" hz ">;"; n++ } END { if (n != 3) { print "clock.sh: not the device tree I know" > "/dev/stderr"; exit 1 } }' > "$3.dts"
$d -q -I dts -O dtb -o "$3" "$3.dts"; rm "$3.dts"
