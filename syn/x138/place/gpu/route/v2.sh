# v2.sh NAME.. (Ubuntu): fetches the router's results from its working folder: rt/NAME.moved.route
. "$(dirname "$(readlink -f "$0")")/../lib/env.sh"
for q in "$@"; do
  cp ~/place16t/work/rt/$q.route rt/$q.moved.route
done
