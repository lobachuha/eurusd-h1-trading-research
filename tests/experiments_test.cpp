#include <cassert>
#include "../ExperimentSignals.mqh"
#include "../TimeExit.mqh"
int main() {
  assert(RangeGate(19, true));
  assert(!RangeGate(20, true));
  assert(RangeGate(26, false));
  assert(TrendDirection(1.2, 1.1, 1.0, false) == 1);
  assert(TrendDirection(1.2, 1.1, 1.0, true) == -1);
  assert(TrendDirection(1.0, 1.0, 1.0, true) == 0);
  assert(MeanExit(1, 1.10, 1.09));
  assert(!MeanExit(1, 1.08, 1.09));
  assert(MeanExit(-1, 1.08, 1.09));
  assert(!MeanExit(-1, 1.10, 1.09));
  assert(!MeanExit(0, 1.10, 1.09));
  assert(!TimeExit(11,12));
  assert(TimeExit(12,12));
  assert(TimeExit(13,12));
  assert(!TimeExit(-1,12));
  assert(!TimeExit(100,0));
}
