"""Where things are. Importing this module also puts Apicula (~/oss/py) on Python's search path."""

import os
import sys

GPU = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # syn/x138/place/gpu
OSS = os.path.expanduser('~/oss')
RT = OSS + '/rt/'  # designs, reports and delay tables of the timing
FS = OSS + '/fs/'  # bitstreams and what was read from them

sys.path.insert(0, OSS + '/py')
