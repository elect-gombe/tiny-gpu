// SDRAM word addresses that the CPU program (syn/host/mcu/demos/toon.cpp) and the shaders (toon.cpp beside this) both use
#ifndef TOON_LAYOUT_H
#define TOON_LAYOUT_H
#define MAP 0x178000u                   // SHADOW: the map of depths: 128 x 64 texels of 16 bits, 512 words a row, the model lies on its side in it (more of a row is in the data cache at once)
#define MATS 0x1D4000u                  // VMD: a matrix for each bone, 16 words a bone, 12 used
#endif
