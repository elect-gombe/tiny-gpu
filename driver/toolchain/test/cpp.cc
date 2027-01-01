// C++: exceptions, shared_ptr between threads, condition variables (libstdc++ brings its own atomic instructions)
#include <algorithm>
#include <condition_variable>
#include <cstdio>
#include <map>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>
int main()
{
	std::map<std::string, int> m; for (int i = 0; i < 5000; i++) m[std::to_string(i * 7919 % 5003)] += i & 63; long s = 0; for (auto &x : m) s = s * 3 % 1000003 + x.second;
	int caught = 0; for (int i = 0; i < 100; i++) try { if (i % 3 == 0) throw std::runtime_error("x" + std::to_string(i)); } catch (const std::exception &e) { caught += e.what()[0] == 'x'; }
	auto p = std::make_shared<int>(5); std::mutex k; std::condition_variable c; int turn = 0, n = 0; std::vector<std::thread> t;
	for (int id = 0; id < 4; id++) t.emplace_back([&, id, p] { for (int i = 0; i < 200; i++) { std::shared_ptr<int> q = p; std::unique_lock<std::mutex> l(k); c.wait(l, [&] { return turn == id; }); n += *q; turn = (turn + 1) % 4; c.notify_all(); } });
	for (auto &x : t) x.join();
	t.clear(); bool ok = caught == 34 && n == 4000 && p.use_count() == 1;
	printf("C++: sum %ld, %d caught, %d, %ld owner: %s\n", s, caught, n, p.use_count(), ok ? "right" : "WRONG"); return !ok;
}
